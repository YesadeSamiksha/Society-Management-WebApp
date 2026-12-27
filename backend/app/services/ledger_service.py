from datetime import date, datetime, time, timezone
from decimal import Decimal
import math
from typing import Any, Dict, List, Optional, Tuple
from bson import ObjectId
from pymongo.asynchronous.client_session import AsyncClientSession
from pymongo.asynchronous.database import AsyncDatabase
from pymongo.errors import DuplicateKeyError

from app.db.decimal_utils import round_currency, to_decimal, to_decimal128
from app.db.tenant import tenant_query


def _to_utc_dt(d: date | datetime) -> datetime:
    if isinstance(d, datetime):
        return d if d.tzinfo else d.replace(tzinfo=timezone.utc)
    return datetime.combine(d, time.min, tzinfo=timezone.utc)


def _date_iso(d: Any) -> str:
    if isinstance(d, datetime):
        return d.date().isoformat()
    if isinstance(d, date):
        return d.isoformat()
    return str(d)


async def record_ledger_entry(
    db: AsyncDatabase,
    *,
    society_id: Optional[ObjectId],
    flat_id: ObjectId,
    resident_id: Optional[ObjectId],
    transaction_date: date | datetime,
    entry_type: str,
    source_type: str,
    source_id: ObjectId,
    description: str,
    debit: Decimal = Decimal("0.00"),
    credit: Decimal = Decimal("0.00"),
    reference_number: Optional[str] = None,
    metadata: Optional[Dict[str, Any]] = None,
    session: Optional[AsyncClientSession] = None,
) -> Optional[ObjectId]:
    """
    Append an immutable member_ledger_entries record inside the caller's MongoDB session.
    No-ops safely if the database mock lacks member_ledger_entries or amount is 0.00.
    Idempotent on (society_id, source_type, source_id, entry_type).
    """
    if not hasattr(db, "member_ledger_entries"):
        return None

    debit_amt = round_currency(debit)
    credit_amt = round_currency(credit)
    if debit_amt < Decimal("0.00") or credit_amt < Decimal("0.00"):
        raise ValueError("Ledger debit and credit amounts must be non-negative.")
    if debit_amt == Decimal("0.00") and credit_amt == Decimal("0.00"):
        return None

    dedup_filter = tenant_query(
        society_id,
        {"source_type": source_type, "source_id": source_id, "entry_type": entry_type},
    )
    existing = await db.member_ledger_entries.find_one(dedup_filter, session=session)
    if existing is not None:
        return existing["_id"]

    now = datetime.now(timezone.utc)
    doc: Dict[str, Any] = {
        "flat_id": flat_id,
        "resident_id": resident_id,
        "transaction_date": _to_utc_dt(transaction_date),
        "entry_type": entry_type,
        "source_type": source_type,
        "source_id": source_id,
        "description": description,
        "debit": to_decimal128(debit_amt),
        "credit": to_decimal128(credit_amt),
        "reference_number": reference_number,
        "metadata": metadata or {},
        "created_at": now,
    }
    if society_id is not None:
        doc["society_id"] = society_id

    try:
        res = await db.member_ledger_entries.insert_one(doc, session=session)
        return res.inserted_id
    except DuplicateKeyError:
        found = await db.member_ledger_entries.find_one(dedup_filter, session=session)
        return found["_id"] if found else None


async def list_member_ledger(
    db: AsyncDatabase,
    *,
    society_id: Optional[ObjectId],
    flat_id: Optional[str] = None,
    allowed_flat_ids: Optional[Tuple[ObjectId, ...]] = None,
    from_date: Optional[date] = None,
    to_date: Optional[date] = None,
    entry_type: Optional[str] = None,
    page: int = 1,
    page_size: int = 50,
) -> Dict[str, Any]:
    if society_id is None:
        raise PermissionError("Society context is required.")

    query: Dict[str, Any] = tenant_query(society_id)
    if flat_id:
        if not ObjectId.is_valid(flat_id):
            raise ValueError("Invalid flat_id.")
        f_oid = ObjectId(flat_id)
        if allowed_flat_ids is not None and f_oid not in allowed_flat_ids:
            raise PermissionError("Access denied for this flat unit.")
        query["flat_id"] = f_oid
    elif allowed_flat_ids is not None:
        query["flat_id"] = {"$in": list(allowed_flat_ids)}

    all_entries = await db.member_ledger_entries.find(query).to_list(length=10000)
    all_entries.sort(
        key=lambda d: (
            _to_utc_dt(d["transaction_date"]),
            _to_utc_dt(d.get("created_at") or d["transaction_date"]),
            str(d["_id"]),
        )
    )

    flats_by_id = {
        f["_id"]: f for f in await db.flats.find(tenant_query(society_id)).to_list(length=2000)
    }

    from_dt = _to_utc_dt(from_date) if from_date else None
    to_dt = _to_utc_dt(to_date) if to_date else None

    opening_balance = Decimal("0.00")
    running = Decimal("0.00")
    in_range_items: List[Dict[str, Any]] = []

    for d in all_entries:
        tx_dt = _to_utc_dt(d["transaction_date"])
        dr = round_currency(to_decimal(d.get("debit", "0.00")))
        cr = round_currency(to_decimal(d.get("credit", "0.00")))
        running = round_currency(running + dr - cr)

        if from_dt and tx_dt < from_dt:
            opening_balance = running
            continue
        if to_dt and tx_dt > to_dt:
            continue
        if entry_type and d.get("entry_type") != entry_type:
            continue

        flat = flats_by_id.get(d["flat_id"], {})
        in_range_items.append({
            "id": str(d["_id"]),
            "society_id": str(d["society_id"]) if d.get("society_id") else None,
            "flat_id": str(d["flat_id"]),
            "flat_number": flat.get("flat_number", ""),
            "resident_id": str(d["resident_id"]) if d.get("resident_id") else None,
            "transaction_date": _date_iso(tx_dt),
            "entry_type": d["entry_type"],
            "source_type": d["source_type"],
            "source_id": str(d["source_id"]),
            "description": d.get("description", ""),
            "debit": str(dr),
            "credit": str(cr),
            "running_balance": str(running),
            "reference_number": d.get("reference_number"),
            "created_at": d.get("created_at"),
            "metadata": d.get("metadata", {}),
        })

    total = len(in_range_items)
    total_pages = max(1, math.ceil(total / page_size))
    start = (page - 1) * page_size
    paged = in_range_items[start : start + page_size]

    return {
        "items": paged,
        "total": total,
        "page": page,
        "page_size": page_size,
        "total_pages": total_pages,
        "opening_balance": str(round_currency(opening_balance)),
        "closing_balance": str(round_currency(running)),
    }


async def get_outstanding_dues(
    db: AsyncDatabase,
    *,
    society_id: Optional[ObjectId],
    wing: Optional[str] = None,
    flat_id: Optional[str] = None,
) -> Dict[str, Any]:
    if society_id is None:
        raise PermissionError("Society context is required.")

    flat_filter: Dict[str, Any] = {}
    if wing:
        flat_filter["wing"] = wing
    if flat_id:
        if not ObjectId.is_valid(flat_id):
            raise ValueError("Invalid flat_id.")
        flat_filter["_id"] = ObjectId(flat_id)

    flats = await db.flats.find(tenant_query(society_id, flat_filter)).to_list(length=2000)
    flats_by_id = {f["_id"]: f for f in flats}

    residents_by_flat: Dict[ObjectId, dict] = {}
    for r in await db.residents.find(tenant_query(society_id, {"is_active": True})).to_list(length=2000):
        fid = r["flat_id"]
        if fid not in residents_by_flat or r.get("is_primary"):
            residents_by_flat[fid] = r

    bill_query = tenant_query(society_id)
    if flat_id:
        bill_query["flat_id"] = ObjectId(flat_id)
    bills = await db.bills.find(bill_query).to_list(length=10000)

    agg: Dict[ObjectId, Dict[str, Any]] = {}
    for b in bills:
        fid = b["flat_id"]
        if fid not in flats_by_id:
            continue
        bucket = agg.setdefault(
            fid,
            {
                "billed": Decimal("0.00"),
                "paid": Decimal("0.00"),
                "credits": Decimal("0.00"),
                "principal": Decimal("0.00"),
                "interest": Decimal("0.00"),
                "outstanding": Decimal("0.00"),
                "unreconciled": 0,
                "bill_refs": [],
            },
        )
        if b.get("balance_reconciled") is False or b.get("balance_due") is None or b.get("status") == "unreconciled_historical":
            bucket["unreconciled"] += 1
            bucket["bill_refs"].append(b["bill_number"])
            continue

        bal = to_decimal(b["balance_due"])
        bucket["billed"] += to_decimal(b.get("total_payable", "0.00"))
        bucket["paid"] += to_decimal(b.get("paid_amount", "0.00"))
        bucket["credits"] += to_decimal(b.get("approved_credit_applied", "0.00"))
        bucket["principal"] += to_decimal(b.get("previous_outstanding_principal", "0.00"))
        bucket["interest"] += to_decimal(b.get("accumulated_interest", "0.00"))
        bucket["outstanding"] += bal
        if bal > Decimal("0.00"):
            bucket["bill_refs"].append(b["bill_number"])

    items: List[Dict[str, Any]] = []
    grand_out = Decimal("0.00")
    grand_prin = Decimal("0.00")
    grand_int = Decimal("0.00")

    for fid, data in agg.items():
        if data["outstanding"] <= Decimal("0.00") and data["unreconciled"] == 0:
            continue
        flat = flats_by_id[fid]
        res = residents_by_flat.get(fid, {})
        items.append({
            "flat_id": str(fid),
            "flat_number": flat.get("flat_number", ""),
            "resident_name": res.get("full_name", ""),
            "total_billed": str(round_currency(data["billed"])),
            "total_paid": str(round_currency(data["paid"])),
            "applied_credits": str(round_currency(data["credits"])),
            "outstanding_principal": str(round_currency(data["principal"])),
            "outstanding_interest": str(round_currency(data["interest"])),
            "total_outstanding": str(round_currency(data["outstanding"])),
            "unreconciled_bills_count": data["unreconciled"],
            "bill_references": data["bill_refs"],
        })
        grand_out += data["outstanding"]
        grand_prin += data["principal"]
        grand_int += data["interest"]

    items.sort(key=lambda x: x["flat_number"])
    return {
        "items": items,
        "total_flats_with_dues": len(items),
        "grand_total_outstanding": str(round_currency(grand_out)),
        "grand_total_principal": str(round_currency(grand_prin)),
        "grand_total_interest": str(round_currency(grand_int)),
    }
