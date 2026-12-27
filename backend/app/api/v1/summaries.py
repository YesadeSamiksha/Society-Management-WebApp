from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal
from fastapi import APIRouter, Depends

from app.core.rbac import AuthContext
from app.core.security import get_current_admin, require_permission
from app.db.client import get_db
from app.db.decimal_utils import round_currency, to_decimal
from app.db.tenant import tenant_query

router = APIRouter(prefix="/summaries", tags=["summaries"], dependencies=[Depends(get_current_admin)])


@router.get("/overview")
async def get_billing_summary(
    approaching_days: int = 5,
    auth: AuthContext = Depends(require_permission("summaries:read")),
):
    db = get_db()
    today = date.today()
    today_dt = datetime.combine(today, time.min, tzinfo=timezone.utc)
    approaching_dt = datetime.combine(today + timedelta(days=approaching_days), time.min, tzinfo=timezone.utc)

    society_id = auth.society_id if isinstance(auth, AuthContext) else None
    total_flats = await db.flats.count_documents(tenant_query(society_id))
    total_residents = await db.residents.count_documents(tenant_query(society_id, {"is_active": True}))
    total_payments = await db.payments.count_documents(
        tenant_query(society_id, {"entry_type": {"$ne": "reversal"}})
    )
    bills = await db.bills.find(tenant_query(society_id)).to_list(length=5000)

    undistributed = 0
    within_deadline = 0
    approaching_deadline = 0
    overdue = 0
    unreconciled_bills = 0
    outstanding_principal = Decimal("0.00")
    accumulated_interest = Decimal("0.00")
    total_due = Decimal("0.00")
    total_collected = Decimal("0.00")
    unreconciled_original_total = Decimal("0.00")

    for b in bills:
        total_collected += to_decimal(b.get("paid_amount", "0.00"))

        if b.get("balance_reconciled") is False or b.get("balance_due") is None or b.get("status") == "unreconciled_historical":
            unreconciled_bills += 1
            unreconciled_original_total += to_decimal(b.get("total_payable", "0.00"))
            continue

        outstanding_principal += to_decimal(b.get("previous_outstanding_principal", "0.00"))
        accumulated_interest += to_decimal(b.get("accumulated_interest", "0.00"))
        total_due += to_decimal(b["balance_due"])

        if b.get("status") == "paid":
            continue
        if b.get("distribution_status") == "undistributed":
            undistributed += 1
        elif b.get("due_date"):
            due_dt = b["due_date"]
            if due_dt < today_dt:
                overdue += 1
            elif due_dt <= approaching_dt:
                approaching_deadline += 1
            else:
                within_deadline += 1

    return {
        "total_flats": total_flats,
        "total_residents": total_residents,
        "total_bills": len(bills),
        "total_payments": total_payments,
        "undistributed_bills": undistributed,
        "within_deadline_bills": within_deadline,
        "approaching_deadline_bills": approaching_deadline,
        "overdue_bills": overdue,
        "unreconciled_bills": unreconciled_bills,
        "outstanding_principal": str(round_currency(outstanding_principal)),
        "accumulated_interest": str(round_currency(accumulated_interest)),
        "total_amount_due": str(round_currency(total_due)),
        "unreconciled_original_total": str(round_currency(unreconciled_original_total)),
        "total_collected": str(round_currency(total_collected)),
    }
