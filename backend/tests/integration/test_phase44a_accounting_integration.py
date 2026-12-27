from datetime import date, datetime, timezone
from decimal import Decimal
from bson import ObjectId
from bson.decimal128 import Decimal128
import pytest

from app.schemas.accounting import (
    AccountCreateRequest,
    AccountingMappingBulkUpdateRequest,
    AccountingMappingItemInput,
    AccountingPeriodCreateRequest,
    BankAccountCreateRequest,
    BankAccountUpdateRequest,
    OpeningBalanceDraftRequest,
    OpeningBalanceLineInput,
    SocietyAccountingConfigUpdateRequest,
)
from app.schemas.billing import BillGenerateRequest, ChargeLineItem
from app.services.accounting_foundation_service import (
    compute_accounting_readiness,
    create_account,
    create_bank_account,
    create_opening_balance_draft,
    create_period,
    seed_system_control_accounts,
    update_accounting_config,
    update_accounting_mappings,
    update_bank_account,
)
from app.services.billing_service import generate_bill


async def test_integration_phase44a_indexes_decimal128_and_backward_compatibility(mongo_test_db):
    db, _, run_tag, tracked = mongo_test_db
    soc_id = ObjectId()
    flat_id = ObjectId()
    now = datetime.now(timezone.utc)
    syn_year = 2050 + (int(run_tag[-4:], 16) % 45)

    tracked.setdefault("societies", []).append(soc_id)
    tracked["flats"].append(flat_id)
    tracked["counters"].append(f"{soc_id}:bill_{syn_year}_10")

    await db.societies.insert_one({
        "_id": soc_id,
        "code": f"P44A-{run_tag}",
        "name": f"Phase 4.4A Society {run_tag}",
        "financial_year_start": "04-01",
        "status": "Active",
        "created_at": now,
        "updated_at": now,
    })
    await db.flats.insert_one({
        "_id": flat_id,
        "society_id": soc_id,
        "flat_number": f"P44A-{run_tag}",
        "status": "occupied",
        "created_at": now,
    })

    # Verify Phase 4.4A indexes exist
    for col in (
        "chart_of_accounts",
        "accounting_periods",
        "society_accounting_configs",
        "society_accounting_mappings",
        "bank_accounts",
        "opening_balance_drafts",
    ):
        assert len(await db[col].index_information()) >= 2, f"Missing indexes on {col}"

    # Backward compatibility: accounting_enabled is False (not configured) -> billing still works unchanged
    bill = await generate_bill(
        db,
        BillGenerateRequest(
            flat_id=str(flat_id),
            period_year=syn_year,
            period_month=10,
            bill_date=date(syn_year, 10, 1),
            previous_outstanding_principal=Decimal("0.00"),
            line_items=[ChargeLineItem(code="maintenance", description="Maintenance", amount=Decimal("1200.00"))],
        ),
        society_id=soc_id,
    )
    tracked["bills"].append(bill["_id"])
    assert await db.journal_entries.count_documents({"society_id": soc_id}) == 0

    # Configure accounting foundation & opening balance draft (Decimal128)
    controls = {c["control_role"]: c for c in await seed_system_control_accounts(db, soc_id)}
    inc = await create_account(
        db, soc_id,
        AccountCreateRequest(code="INC-M", name="Maint", account_group="Income", account_type="Operating Income", normal_balance="Credit"),
    )
    inti = await create_account(
        db, soc_id,
        AccountCreateRequest(code="INC-I", name="Int", account_group="Income", account_type="Operating Income", normal_balance="Credit"),
    )
    ap = await create_account(
        db, soc_id,
        AccountCreateRequest(code="LIAB-AP", name="AP", account_group="Liability", account_type="Current Liability", normal_balance="Credit"),
    )
    await create_period(
        db, soc_id,
        AccountingPeriodCreateRequest(financial_year=f"{syn_year}-{syn_year+1}", start_date=date(syn_year, 4, 1), end_date=date(syn_year+1, 3, 31)),
    )
    await update_accounting_mappings(
        db, soc_id,
        AccountingMappingBulkUpdateRequest(mappings=[
            AccountingMappingItemInput(event_key="maintenance_income", coa_account_id=inc["id"]),
            AccountingMappingItemInput(event_key="interest_income", coa_account_id=inti["id"]),
            AccountingMappingItemInput(event_key="member_receivables_control", coa_account_id=controls["member_receivables_control"]["id"]),
            AccountingMappingItemInput(event_key="advance_credit_liability", coa_account_id=controls["advance_credit_liability"]["id"]),
            AccountingMappingItemInput(event_key="cash", coa_account_id=controls["cash"]["id"]),
            AccountingMappingItemInput(event_key="bank", coa_account_id=controls["bank"]["id"]),
            AccountingMappingItemInput(event_key="vendor_payable", coa_account_id=ap["id"]),
        ]),
    )
    bank1 = await create_bank_account(
        db, soc_id,
        BankAccountCreateRequest(
            account_display_name=f"Bank-{run_tag}",
            bank_name="HDFC",
            account_holder_name="Test CHS",
            account_number="998877665544",
            coa_account_id=controls["bank"]["id"],
            opening_balance=Decimal("10000.00"),
            is_primary=True,
        ),
    )
    bank2 = await create_bank_account(
        db, soc_id,
        BankAccountCreateRequest(
            account_display_name=f"Bank2-{run_tag}",
            bank_name="ICICI",
            account_holder_name="Test CHS",
            account_number="554433221100",
            coa_account_id=controls["bank"]["id"],
            opening_balance=Decimal("0.00"),
            is_primary=False,
        ),
    )
    await update_bank_account(db, soc_id, bank2["id"], BankAccountUpdateRequest(is_primary=True))
    b1_after = await db.bank_accounts.find_one({"_id": ObjectId(bank1["id"])})
    b2_after = await db.bank_accounts.find_one({"_id": ObjectId(bank2["id"])})
    assert b1_after["is_primary"] is False
    assert b2_after["is_primary"] is True
    await update_accounting_config(
        db, soc_id,
        SocietyAccountingConfigUpdateRequest(accounting_enabled=True, accounting_go_live_date=date(syn_year, 4, 1)),
    )
    readiness = await compute_accounting_readiness(db, soc_id)
    assert readiness["is_ready"] is True

    ob = await create_opening_balance_draft(
        db, soc_id,
        OpeningBalanceDraftRequest(
            idempotency_key=f"ob-{run_tag}",
            go_live_date=date(syn_year, 4, 1),
            supporting_reference="Audited Opening Trial",
            lines=[
                OpeningBalanceLineInput(coa_account_id=controls["bank"]["id"], debit=Decimal("10000.00")),
                OpeningBalanceLineInput(coa_account_id=ap["id"], credit=Decimal("10000.00")),
            ],
        ),
    )
    ob_raw = await db.opening_balance_drafts.find_one({"_id": ObjectId(ob["id"])})
    assert isinstance(ob_raw["total_debit"], Decimal128)
    assert isinstance(ob_raw["total_credit"], Decimal128)

    # Track all created Phase 4.4A docs for cleanup
    for col in (
        "chart_of_accounts",
        "accounting_periods",
        "society_accounting_configs",
        "society_accounting_mappings",
        "bank_accounts",
        "opening_balance_drafts",
        "member_ledger_entries",
        "audit_logs",
    ):
        for d in await db[col].find({"society_id": soc_id}).to_list(length=200):
            tracked.setdefault(col, []).append(d["_id"])
