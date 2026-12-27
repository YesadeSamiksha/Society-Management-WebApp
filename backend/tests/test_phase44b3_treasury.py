from datetime import date, datetime, timezone
from decimal import Decimal
from bson import ObjectId
from bson.decimal128 import Decimal128
from fastapi.testclient import TestClient
import pytest

from app.core.rbac import (
    ROLE_ACCOUNTANT,
    ROLE_COMMITTEE_MEMBER,
    ROLE_RESIDENT,
    ROLE_SOCIETY_ADMIN,
    ROLE_STAFF,
)
from app.core.security import create_access_token
from app.main import app
from app.schemas.accounting import (
    AccountingMappingBulkUpdateRequest,
    AccountingMappingItemInput,
    MakerCheckerConfig,
    MakerCheckerOperationPolicy,
    SocietyAccountingConfigUpdateRequest,
    TaxConfigMetadata,
)
from app.schemas.treasury import IncomeExpenseCreateRequest, VendorInvoiceCreateRequest
from app.services import treasury_service
from app.services.accounting_foundation_service import (
    update_accounting_config,
    update_accounting_mappings,
)
from app.services.society_structure_service import DuplicateResourceError
from app.services.treasury_service import (
    approve_income_expense,
    approve_vendor_invoice,
    create_income_expense,
    create_vendor_invoice,
    post_income_expense,
    post_vendor_invoice,
    reject_vendor_invoice,
    reverse_income_expense,
    reverse_vendor_invoice,
)
from tests.test_phase44b1_journal_engine import _InMemoryCollection, _make_db, _setup_ready_society


def _make_treasury_db():
    db = _make_db()
    db.vendors = _InMemoryCollection()
    db.vendor_invoices = _InMemoryCollection(
        unique_fields=[("society_id", "vendor_id", "invoice_no"), ("society_id", "idempotency_key")]
    )
    db.income_expenses = _InMemoryCollection(unique_fields=[("society_id", "idempotency_key")])
    return db


async def _setup_treasury_society(db, soc_id: ObjectId, *, gst_enabled=False, tds_enabled=False, mc_enabled=False):
    controls, inc_m, liab_ap, exp_rep, exp_sec = await _setup_ready_society(db, soc_id, maker_checker_enabled=False)
    if gst_enabled or tds_enabled:
        await update_accounting_mappings(
            db,
            soc_id,
            AccountingMappingBulkUpdateRequest(mappings=[
                AccountingMappingItemInput(event_key="input_tax_credit", coa_account_id=controls["input_tax_credit"]["id"]),
                AccountingMappingItemInput(event_key="tax_payable", coa_account_id=controls["tax_payable"]["id"]),
            ]),
        )
    await update_accounting_config(
        db,
        soc_id,
        SocietyAccountingConfigUpdateRequest(
            accounting_enabled=True,
            accounting_go_live_date=date(2026, 4, 1),
            accounting_basis="Accrual",
            maker_checker=MakerCheckerConfig(
                vendor_invoices=MakerCheckerOperationPolicy(enabled=mc_enabled, require_distinct_approver=True),
                expenses=MakerCheckerOperationPolicy(enabled=mc_enabled, require_distinct_approver=True),
            ),
            gst_config=TaxConfigMetadata(enabled=gst_enabled),
            tds_config=TaxConfigMetadata(enabled=tds_enabled),
        ),
    )
    vendor_oid = ObjectId()
    await db.vendors.insert_one({
        "_id": vendor_oid,
        "society_id": soc_id,
        "name": "Apex Lift Services",
        "service_category": "Lift Maintenance",
        "status": "Active",
    })
    return controls, inc_m, liab_ap, exp_rep, exp_sec, str(vendor_oid)


@pytest.mark.asyncio
async def test_vendor_invoice_configurable_gst_tds_payment_and_reversal():
    db = _make_treasury_db()
    soc_a = ObjectId()

    # 1. Without GST/TDS enabled -> requesting GST or TDS is rejected
    controls, inc_m, liab_ap, exp_rep, _, vendor_id = await _setup_treasury_society(
        db, soc_a, gst_enabled=False, tds_enabled=False, mc_enabled=False
    )
    with pytest.raises(ValueError, match="GST is not enabled"):
        await create_vendor_invoice(
            db, soc_a,
            VendorInvoiceCreateRequest(
                idempotency_key="vi-nogst-1",
                vendor_id=vendor_id,
                invoice_no="INV-001",
                invoice_date=date(2026, 4, 10),
                expense_account_id=exp_rep["id"],
                base_amount=Decimal("1000.00"),
                gst_rate_percent=Decimal("18.00"),
                description="Lift AMC",
            ),
        )

    # 2. Enable society-configured GST & TDS -> 4-line balanced GL posting
    await update_accounting_mappings(
        db, soc_a,
        AccountingMappingBulkUpdateRequest(mappings=[
            AccountingMappingItemInput(event_key="input_tax_credit", coa_account_id=controls["input_tax_credit"]["id"]),
            AccountingMappingItemInput(event_key="tax_payable", coa_account_id=controls["tax_payable"]["id"]),
        ]),
    )
    await update_accounting_config(
        db, soc_a,
        SocietyAccountingConfigUpdateRequest(
            gst_config=TaxConfigMetadata(enabled=True),
            tds_config=TaxConfigMetadata(enabled=True),
        ),
    )

    vi = await create_vendor_invoice(
        db, soc_a,
        VendorInvoiceCreateRequest(
            idempotency_key="vi-tax-001",
            vendor_id=vendor_id,
            invoice_no="INV-TAX-1",
            invoice_date=date(2026, 4, 12),
            expense_account_id=exp_rep["id"],
            base_amount=Decimal("10000.00"),
            gst_rate_percent=Decimal("18.00"),
            tds_rate_percent=Decimal("2.00"),
            description="Annual Lift AMC",
        ),
        actor="admin1",
    )
    assert vi["gst_amount"] == "1800.00"
    assert vi["tds_amount"] == "200.00"
    assert vi["gross_amount"] == "11800.00"
    assert vi["net_payable"] == "11600.00"

    # Idempotent retry returns same draft
    vi_retry = await create_vendor_invoice(
        db, soc_a,
        VendorInvoiceCreateRequest(
            idempotency_key="vi-tax-001",
            vendor_id=vendor_id,
            invoice_no="INV-TAX-1",
            invoice_date=date(2026, 4, 12),
            expense_account_id=exp_rep["id"],
            base_amount=Decimal("10000.00"),
            gst_rate_percent=Decimal("18.00"),
            tds_rate_percent=Decimal("2.00"),
            description="Annual Lift AMC",
        ),
        actor="admin1",
    )
    assert vi_retry["id"] == vi["id"]

    posted_vi = await post_vendor_invoice(db, soc_a, vi["id"], actor="admin1")
    assert posted_vi["status"] == "Approved"
    je = await db.journal_entries.find_one({"_id": ObjectId(posted_vi["journal_entry_id"])})
    assert isinstance(je["total_debit"], Decimal128)
    assert je["total_debit"].to_decimal() == Decimal("11800.00")
    assert je["total_credit"].to_decimal() == Decimal("11800.00")

    # 3. Partial payment (5,000) -> Partially_Paid; cannot reverse invoice while paid_amount > 0
    pay1 = await create_income_expense(
        db, soc_a,
        IncomeExpenseCreateRequest(
            idempotency_key="vp-000001",
            entry_type="Expense",
            entry_date=date(2026, 4, 15),
            vendor_invoice_id=vi["id"],
            payment_mode="NEFT",
            amount=Decimal("5000.00"),
            narration="Part payment to Apex",
        ),
        actor="admin1",
    )
    posted_pay1 = await post_income_expense(db, soc_a, pay1["id"], actor="admin1")
    assert posted_pay1["status"] == "Posted"
    vi_mid = await db.vendor_invoices.find_one({"_id": ObjectId(vi["id"])})
    assert vi_mid["status"] == "Partially_Paid"
    assert vi_mid["balance_due"].to_decimal() == Decimal("6600.00")

    with pytest.raises(ValueError, match="Only Approved unpaid"):
        await reverse_vendor_invoice(db, soc_a, vi["id"], idempotency_key="rvi-fail-1", reason="Try rev")

    # Reverse payment -> restores balance_due to 11,600.00 and status to Approved -> then invoice can be reversed
    await reverse_income_expense(db, soc_a, pay1["id"], idempotency_key="rvp-0001", reason="Cheque returned")
    vi_restored = await db.vendor_invoices.find_one({"_id": ObjectId(vi["id"])})
    assert vi_restored["status"] == "Approved"
    assert vi_restored["balance_due"].to_decimal() == Decimal("11600.00")

    rev_vi = await reverse_vendor_invoice(db, soc_a, vi["id"], idempotency_key="rvi-ok-1", reason="Cancelled AMC")
    assert rev_vi["status"] == "Reversed"
    assert rev_vi["reversal_journal_entry_id"] is not None


@pytest.mark.asyncio
async def test_treasury_maker_checker_income_and_rollback(monkeypatch):
    db = _make_treasury_db()
    soc_a = ObjectId()
    soc_b = ObjectId()
    _, inc_m, _, exp_rep, _, vendor_a = await _setup_treasury_society(db, soc_a, mc_enabled=True)
    await _setup_treasury_society(db, soc_b, mc_enabled=True)

    # Maker-checker on vendor invoice: self-approval rejected, distinct approver succeeds
    vi = await create_vendor_invoice(
        db, soc_a,
        VendorInvoiceCreateRequest(
            idempotency_key="vi-mc-001",
            vendor_id=vendor_a,
            invoice_no="INV-MC-1",
            invoice_date=date(2026, 4, 18),
            expense_account_id=exp_rep["id"],
            base_amount=Decimal("2000.00"),
            description="MC Invoice",
        ),
        actor="maker1",
    )
    assert vi["status"] == "Pending_Approval"
    with pytest.raises(ValueError, match="Only Draft"):
        await post_vendor_invoice(db, soc_a, vi["id"], actor="maker1")
    with pytest.raises(PermissionError, match="prohibits approving your own"):
        await approve_vendor_invoice(db, soc_a, vi["id"], actor="maker1")

    approved_vi = await approve_vendor_invoice(db, soc_a, vi["id"], actor="checker1")
    assert approved_vi["status"] == "Approved"
    assert approved_vi["approved_by"] == "checker1"

    # Cross-society vendor rejected
    with pytest.raises(ValueError, match="Active vendor not found"):
        await create_vendor_invoice(
            db, soc_b,
            VendorInvoiceCreateRequest(
                idempotency_key="vi-cross-1",
                vendor_id=vendor_a,
                invoice_no="INV-X",
                invoice_date=date(2026, 4, 18),
                expense_account_id=exp_rep["id"],
                base_amount=Decimal("100.00"),
                description="Cross",
            ),
        )

    # Direct Income (Cash) -> Draft -> Post -> Reversal
    inc_entry = await create_income_expense(
        db, soc_a,
        IncomeExpenseCreateRequest(
            idempotency_key="inc-cash-1",
            entry_type="Income",
            entry_date=date(2026, 4, 19),
            coa_account_id=inc_m["id"],
            payment_mode="Cash",
            amount=Decimal("1500.00"),
            narration="Clubhouse booking income",
        ),
        actor="maker1",
    )
    posted_inc = await post_income_expense(db, soc_a, inc_entry["id"], actor="maker1")
    assert posted_inc["status"] == "Posted"
    rev_inc = await reverse_income_expense(db, soc_a, inc_entry["id"], idempotency_key="rinc-1", reason="Refund")
    assert rev_inc["status"] == "Reversed"

    # Rollback on GL failure during expense posting
    exp_entry = await create_income_expense(
        db, soc_a,
        IncomeExpenseCreateRequest(
            idempotency_key="exp-rb-01",
            entry_type="Expense",
            entry_date=date(2026, 4, 20),
            coa_account_id=exp_rep["id"],
            payment_mode="NEFT",
            amount=Decimal("800.00"),
            narration="Rollback expense",
        ),
        actor="maker1",
    )
    async def _fail_post(*args, **kwargs):
        raise RuntimeError("simulated gl failure")
    monkeypatch.setattr(treasury_service, "post_journal_entry", _fail_post)
    with pytest.raises(RuntimeError, match="simulated gl failure"):
        await approve_income_expense(db, soc_a, exp_entry["id"], actor="checker1")
    exp_after = await db.income_expenses.find_one({"_id": ObjectId(exp_entry["id"])})
    assert exp_after["status"] == "Pending_Approval"


@pytest.mark.asyncio
async def test_phase44b3_http_rbac_and_lifecycle(monkeypatch):
    soc_a = ObjectId()
    fake_db = _make_treasury_db()
    _, _, _, exp_rep, _, vendor_id = await _setup_treasury_society(fake_db, soc_a, mc_enabled=True)
    monkeypatch.setattr("app.api.v1.accounting.get_db", lambda: fake_db)
    monkeypatch.setattr("app.core.security.get_db", lambda: fake_db)

    def _hdrs(role: str, user: str):
        tok = create_access_token(subject=user, role=role, society_id=str(soc_a))
        return {"Authorization": f"Bearer {tok}"}

    client = TestClient(app)
    admin_m = _hdrs(ROLE_SOCIETY_ADMIN, "admin_m")
    admin_c = _hdrs(ROLE_SOCIETY_ADMIN, "admin_c")
    acct = _hdrs(ROLE_ACCOUNTANT, "acct1")
    comm = _hdrs(ROLE_COMMITTEE_MEMBER, "comm1")
    res = _hdrs(ROLE_RESIDENT, "res1")
    stf = _hdrs(ROLE_STAFF, "stf1")

    assert client.get("/api/v1/accounting/vendor-invoices", headers=res).status_code == 403
    assert client.get("/api/v1/accounting/income-expenses", headers=stf).status_code == 403
    assert client.get("/api/v1/accounting/vendor-invoices", headers=acct).status_code == 200
    assert client.get("/api/v1/accounting/income-expenses", headers=comm).status_code == 200

    assert client.post(
        "/api/v1/accounting/vendor-invoices",
        headers=acct,
        json={
            "idempotency_key": "http-vi-ro",
            "vendor_id": vendor_id,
            "invoice_no": "INV-RO",
            "invoice_date": "2026-04-20",
            "expense_account_id": exp_rep["id"],
            "base_amount": "500.00",
            "description": "RO test",
        },
    ).status_code == 403

    cr = client.post(
        "/api/v1/accounting/vendor-invoices",
        headers=admin_m,
        json={
            "idempotency_key": "http-vi-01",
            "vendor_id": vendor_id,
            "invoice_no": "INV-HTTP-1",
            "invoice_date": "2026-04-20",
            "expense_account_id": exp_rep["id"],
            "base_amount": "500.00",
            "description": "HTTP Invoice",
        },
    )
    assert cr.status_code == 201
    vi_id = cr.json()["id"]
    assert client.post(f"/api/v1/accounting/vendor-invoices/{vi_id}/approve", headers=admin_m).status_code == 403
    assert client.post(f"/api/v1/accounting/vendor-invoices/{vi_id}/approve", headers=acct).status_code == 403
    ap = client.post(f"/api/v1/accounting/vendor-invoices/{vi_id}/approve", headers=admin_c)
    assert ap.status_code == 200
    assert ap.json()["status"] == "Approved"


@pytest.mark.asyncio
async def test_phase44b31_idempotency_hash_tax_validation_and_inconsistent_links():
    db = _make_treasury_db()
    soc_a = ObjectId()
    controls, _, _, exp_rep, inc_misc, vendor_a = await _setup_treasury_society(
        db, soc_a, gst_enabled=True, tds_enabled=True, mc_enabled=False
    )

    # 12. Validation edge cases: due_date < invoice_date, blank strings, ambiguous tax inputs
    with pytest.raises(ValueError, match="due_date"):
        VendorInvoiceCreateRequest(
            idempotency_key="val-date-1",
            vendor_id=vendor_a,
            invoice_no="INV-D1",
            invoice_date=date(2026, 4, 15),
            due_date=date(2026, 4, 10),
            expense_account_id=exp_rep["id"],
            base_amount=Decimal("100.00"),
            description="Valid desc",
        )
    with pytest.raises(ValueError, match="blank"):
        VendorInvoiceCreateRequest(
            idempotency_key="val-blank-1",
            vendor_id=vendor_a,
            invoice_no="   ",
            invoice_date=date(2026, 4, 15),
            expense_account_id=exp_rep["id"],
            base_amount=Decimal("100.00"),
            description="Valid desc",
        )
    with pytest.raises(ValueError, match="not both"):
        VendorInvoiceCreateRequest(
            idempotency_key="val-tax-1",
            vendor_id=vendor_a,
            invoice_no="INV-T1",
            invoice_date=date(2026, 4, 15),
            expense_account_id=exp_rep["id"],
            base_amount=Decimal("100.00"),
            gst_amount=Decimal("18.00"),
            gst_rate_percent=Decimal("18.00"),
            description="Both GST",
        )

    # 2. Same idempotency key with different payload is rejected
    vi = await create_vendor_invoice(
        db, soc_a,
        VendorInvoiceCreateRequest(
            idempotency_key="vi-hash-key-1",
            vendor_id=vendor_a,
            invoice_no="INV-H1",
            invoice_date=date(2026, 4, 15),
            expense_account_id=exp_rep["id"],
            base_amount=Decimal("500.00"),
            description="Hash test",
        ),
    )
    with pytest.raises(DuplicateResourceError, match="different vendor invoice payload"):
        await create_vendor_invoice(
            db, soc_a,
            VendorInvoiceCreateRequest(
                idempotency_key="vi-hash-key-1",
                vendor_id=vendor_a,
                invoice_no="INV-H1",
                invoice_date=date(2026, 4, 15),
                expense_account_id=exp_rep["id"],
                base_amount=Decimal("999.00"),
                description="Hash test",
            ),
        )

    # 11. Inconsistent invoice-to-journal link is rejected
    await post_vendor_invoice(db, soc_a, vi["id"], actor="admin1")
    await db.vendor_invoices.update_one(
        {"_id": ObjectId(vi["id"])},
        {"$set": {"journal_entry_id": ObjectId()}},
    )
    with pytest.raises(ValueError, match="Inconsistent state"):
        await post_vendor_invoice(db, soc_a, vi["id"], actor="admin1")

    # 12. Inconsistent income/expense-to-journal link is rejected (fail closed)
    inc_bad = await create_income_expense(
        db, soc_a,
        IncomeExpenseCreateRequest(
            idempotency_key="ie-bad-link-1",
            entry_type="Expense",
            entry_date=date(2026, 4, 16),
            coa_account_id=exp_rep["id"],
            payment_mode="NEFT",
            amount=Decimal("250.00"),
            narration="Bad link check",
        ),
        actor="maker1",
    )
    await post_income_expense(db, soc_a, inc_bad["id"], actor="admin1")
    await db.income_expenses.update_one(
        {"_id": ObjectId(inc_bad["id"])},
        {"$set": {"journal_entry_id": ObjectId()}},
    )
    with pytest.raises(ValueError, match="Inconsistent state"):
        await post_income_expense(db, soc_a, inc_bad["id"], actor="admin1")
