from datetime import date, datetime, timezone
from decimal import Decimal
from unittest.mock import patch

import pytest
from bson import Decimal128, ObjectId
from fastapi.testclient import TestClient

from app.core.rbac import (
    ROLE_ACCOUNTANT,
    ROLE_COMMITTEE_MEMBER,
    ROLE_RESIDENT,
    ROLE_SOCIETY_ADMIN,
    ROLE_STAFF,
)
from app.core.security import create_access_token
from app.db.decimal_utils import to_decimal128
from app.main import app
from app.schemas.billing import BillGenerateRequest, ChargeLineItem
from app.schemas.payment import (
    CreditApplicationRequest,
    CreditReversalRequest,
    ManualAllocationInput,
    PaymentCreateRequest,
    PaymentReversalRequest,
)
from app.services.billing_service import generate_bill
from app.services.credit_service import apply_advance_credit, reverse_advance_credit
from app.services.ledger_service import record_ledger_entry
from app.services.payment_service import record_payment, reverse_payment
from tests.test_phase42_tenancy_rbac import _make_fake_db
from tests.test_phase43b_maintenance_config import _FakeClient


@pytest.mark.asyncio
async def test_ledger_entries_across_bill_payment_credit_and_reversals():
    db, ids = _make_fake_db()
    await db.billing_settings.insert_one({"code": "default", "allocation_mode": "MANUAL", "policy_version": 1})
    fake_client = _FakeClient()

    with patch("app.services.billing_service.get_client", return_value=fake_client), \
         patch("app.services.payment_service.get_client", return_value=fake_client), \
         patch("app.services.credit_service.get_client", return_value=fake_client):
        # 1. Generate bill for flat2_s1 -> Debit 2000.00
        bill = await generate_bill(
            db,
            BillGenerateRequest(
                flat_id=str(ids.flat2_s1),
                period_year=2027,
                period_month=1,
                bill_date=date(2027, 1, 1),
                line_items=[ChargeLineItem(code="MAINT", description="Maint", amount=Decimal("2000.00"))],
            ),
            society_id=ids.soc1,
        )
        # Grant opening advance credit on the bill for credit-application test
        await db.bills.update_one(
            {"_id": bill["_id"]},
            {"$set": {"opening_credit_balance": to_decimal128("500.00"), "remaining_advance_credit": to_decimal128("500.00")}},
        )

        # 2. Partial payment 800.00 -> Credit 800.00
        pay = await record_payment(
            db,
            PaymentCreateRequest(
                idempotency_key="p43c-pay-1",
                flat_id=str(ids.flat2_s1),
                bill_id=str(bill["_id"]),
                effective_payment_date=date(2027, 1, 5),
                amount=Decimal("800.00"),
                payment_mode="UPI",
                manual_allocation=ManualAllocationInput(current_charges_amount=Decimal("800.00")),
            ),
            actor="acct1",
            society_id=ids.soc1,
        )

        # 3. Apply advance credit 300.00 -> Credit 300.00
        cred_tx = await apply_advance_credit(
            db,
            str(bill["_id"]),
            CreditApplicationRequest(idempotency_key="p43c-cred-1", amount=Decimal("300.00"), reason="Approved"),
            actor="admin1",
            society_id=ids.soc1,
        )

        # 4. Reverse payment 800.00 -> Debit 800.00
        await reverse_payment(
            db,
            pay["id"],
            PaymentReversalRequest(idempotency_key="p43c-prev-1", reason="Cheque bounce"),
            actor="admin1",
            society_id=ids.soc1,
        )

        # 5. Reverse credit 300.00 -> Debit 300.00
        await reverse_advance_credit(
            db,
            cred_tx["transaction_id"],
            CreditReversalRequest(idempotency_key="p43c-crev-1", reason="Reversal test"),
            actor="admin1",
            society_id=ids.soc1,
        )

    entries = [e for e in db.member_ledger_entries.docs if e["flat_id"] == ids.flat2_s1]
    assert [e["entry_type"] for e in entries] == [
        "bill",
        "payment",
        "credit_application",
        "payment_reversal",
        "credit_reversal",
    ]
    assert isinstance(entries[0]["debit"], Decimal128)
    assert isinstance(entries[1]["credit"], Decimal128)

    # Idempotent retry of record_ledger_entry must NOT duplicate
    dup_id = await record_ledger_entry(
        db,
        society_id=ids.soc1,
        flat_id=ids.flat2_s1,
        resident_id=None,
        transaction_date=date(2027, 1, 1),
        entry_type="bill",
        source_type="bill",
        source_id=bill["_id"],
        description="Duplicate retry",
        debit=Decimal("2000.00"),
    )
    assert dup_id == entries[0]["_id"]
    assert len([e for e in db.member_ledger_entries.docs if e["flat_id"] == ids.flat2_s1]) == 5


@pytest.mark.asyncio
async def test_ledger_rollback_on_failure():
    db, ids = _make_fake_db()
    aborted = {"called": False}

    class _AbortTrackClient(_FakeClient):
        def start_session(self):
            from contextlib import asynccontextmanager

            @asynccontextmanager
            async def _cm():
                class _S:
                    def start_transaction(self):
                        return None
                    def commit_transaction(self):
                        return None
                    def abort_transaction(self):
                        aborted["called"] = True
                yield _S()
            return _cm()

    with patch("app.services.billing_service.get_client", return_value=_AbortTrackClient()), \
         patch("app.services.billing_service.record_ledger_entry", side_effect=RuntimeError("Ledger write failure")):
        with pytest.raises(RuntimeError, match="Ledger write failure"):
            await generate_bill(
                db,
                BillGenerateRequest(
                    flat_id=str(ids.flat2_s1),
                    period_year=2027,
                    period_month=3,
                    bill_date=date(2027, 3, 1),
                    line_items=[ChargeLineItem(code="MAINT", description="Maint", amount=Decimal("1000.00"))],
                ),
                society_id=ids.soc1,
            )
    assert aborted["called"] is True


@pytest.mark.asyncio
async def test_ledger_api_running_balance_opening_balance_rbac_and_dues():
    db, ids = _make_fake_db()
    # Seed chronological ledger entries for flat1_s1 (soc1), flat2_s1 (soc1), flat1_s2 (soc2)
    await record_ledger_entry(
        db, society_id=ids.soc1, flat_id=ids.flat1_s1, resident_id=None,
        transaction_date=date(2026, 11, 1), entry_type="bill", source_type="bill",
        source_id=ObjectId(), description="Nov Bill", debit=Decimal("1500.00"), reference_number="2611001",
    )
    await record_ledger_entry(
        db, society_id=ids.soc1, flat_id=ids.flat1_s1, resident_id=None,
        transaction_date=date(2026, 12, 1), entry_type="bill", source_type="bill",
        source_id=ids.bill1_s1, description="Dec Bill", debit=Decimal("1500.00"), reference_number="2612001",
    )
    await record_ledger_entry(
        db, society_id=ids.soc1, flat_id=ids.flat1_s1, resident_id=None,
        transaction_date=date(2026, 12, 10), entry_type="payment", source_type="payment",
        source_id=ids.pay1_s1, description="Dec Payment", credit=Decimal("500.00"), reference_number="RCPT-1",
    )
    await record_ledger_entry(
        db, society_id=ids.soc2, flat_id=ids.flat1_s2, resident_id=None,
        transaction_date=date(2026, 12, 1), entry_type="bill", source_type="bill",
        source_id=ids.bill1_s2, description="Soc2 Bill", debit=Decimal("2000.00"), reference_number="2612001",
    )

    admin1_tok = create_access_token("admin1", society_id=str(ids.soc1), role=ROLE_SOCIETY_ADMIN)
    acct1_tok = create_access_token("acct1", society_id=str(ids.soc1), role=ROLE_ACCOUNTANT)
    comm1_tok = create_access_token("comm1", society_id=str(ids.soc1), role=ROLE_COMMITTEE_MEMBER)
    staff1_tok = create_access_token("staff1", society_id=str(ids.soc1), role=ROLE_STAFF)
    res1_tok = create_access_token("res1", society_id=str(ids.soc1), role=ROLE_RESIDENT, flat_ids=[str(ids.flat1_s1)])

    with patch("app.core.security.get_db", return_value=db), \
         patch("app.api.v1.finance.get_db", return_value=db):
        client = TestClient(app)

        # Opening balance before 2026-12-01 = 1500.00; closing = 1500 + 1500 - 500 = 2500.00
        r_led = client.get(
            f"/api/v1/finance/ledger?flat_id={ids.flat1_s1}&from_date=2026-12-01",
            headers={"Authorization": f"Bearer {admin1_tok}"},
        )
        assert r_led.status_code == 200
        body = r_led.json()
        assert body["opening_balance"] == "1500.00"
        assert body["closing_balance"] == "2500.00"
        assert [i["running_balance"] for i in body["items"]] == ["3000.00", "2500.00"]

        # Resident sees own flat, 403 on other flat in same society, 403 on /finance/dues
        assert client.get("/api/v1/finance/ledger", headers={"Authorization": f"Bearer {res1_tok}"}).status_code == 200
        assert client.get(f"/api/v1/finance/ledger?flat_id={ids.flat2_s1}", headers={"Authorization": f"Bearer {res1_tok}"}).status_code == 403
        assert client.get("/api/v1/finance/dues", headers={"Authorization": f"Bearer {res1_tok}"}).status_code == 403

        # Staff blocked (403); Accountant & Committee Member allowed (200)
        assert client.get("/api/v1/finance/ledger", headers={"Authorization": f"Bearer {staff1_tok}"}).status_code == 403
        assert client.get("/api/v1/finance/dues", headers={"Authorization": f"Bearer {staff1_tok}"}).status_code == 403
        assert client.get("/api/v1/finance/dues", headers={"Authorization": f"Bearer {acct1_tok}"}).status_code == 200
        assert client.get("/api/v1/finance/dues", headers={"Authorization": f"Bearer {comm1_tok}"}).status_code == 200

        # Dues totals match Society 1 bills only (bill1_s1 balance_due = 1000.00, not Society 2's 2000.00)
        r_dues = client.get("/api/v1/finance/dues", headers={"Authorization": f"Bearer {admin1_tok}"}).json()
        assert r_dues["total_flats_with_dues"] == 1
        assert r_dues["grand_total_outstanding"] == "1000.00"
