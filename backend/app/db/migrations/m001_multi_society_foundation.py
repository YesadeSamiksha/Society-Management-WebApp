"""
Migration m001: Multi-Society Foundation Backfill & Counter Migration.

Safety rules:
- Defaults to dry_run=True (zero database writes).
- Never drops legacy global unique indexes automatically; dropping legacy indexes
  requires calling drop_legacy_global_indexes(..., dry_run=False, approved=True).
- Detects ambiguous/orphaned records instead of silently assigning them.
"""

from __future__ import annotations

import argparse
import asyncio
from datetime import datetime, timezone
from typing import Any, Dict, List
from bson import ObjectId
from pymongo.asynchronous.database import AsyncDatabase

from app.db.indexes import ensure_indexes

TENANT_COLLECTIONS: tuple[str, ...] = (
    "admin_users",
    "billing_settings",
    "flats",
    "residents",
    "bills",
    "bill_distributions",
    "interest_ledger",
    "payments",
    "payment_allocations",
    "reconciliation_operations",
    "receipts",
    "import_batches",
    "audit_logs",
    "credit_transactions",
)

LEGACY_GLOBAL_INDEXES: Dict[str, tuple[str, ...]] = {
    "flats": ("flat_number_1",),
    "bills": ("bill_number_1", "flat_id_1_period_year_1_period_month_1"),
    "receipts": ("receipt_number_1",),
    "billing_settings": ("code_1",),
    "admin_users": ("username_1",),
}


async def run_m001_migration(
    db: AsyncDatabase,
    *,
    dry_run: bool = True,
    society_code: str = "default",
    society_name: str = "Default Housing Society",
) -> Dict[str, Any]:
    now = datetime.now(timezone.utc)
    report: Dict[str, Any] = {
        "migration": "m001_multi_society_foundation",
        "dry_run": dry_run,
        "society_code": society_code,
        "society_id": None,
        "created_society": False,
        "collections": {},
        "counters": {"migrated": 0, "skipped_already_scoped": 0, "ambiguous": []},
        "ambiguous_records": [],
        "indexes_ensured": False,
    }

    # 1. Resolve or create initial society
    soc = await db.societies.find_one({"code": society_code})
    if soc:
        society_id = soc["_id"]
    elif dry_run:
        society_id = ObjectId()
        report["created_society"] = True
    else:
        res = await db.societies.insert_one({
            "code": society_code,
            "name": society_name,
            "financial_year_start": "04-01",
            "status": "Active",
            "created_at": now,
            "updated_at": now,
        })
        society_id = res.inserted_id
        report["created_society"] = True
    report["society_id"] = str(society_id)

    # 2. Detect ambiguous/orphaned records before backfilling
    flat_ids = set(await db.flats.distinct("_id"))
    for col_name in ("residents", "bills", "payments"):
        col = getattr(db, col_name)
        docs = await col.find({"society_id": {"$exists": False}}).to_list(length=5000)
        for d in docs:
            fid = d.get("flat_id")
            if fid is None or fid not in flat_ids:
                report["ambiguous_records"].append({
                    "collection": col_name,
                    "id": str(d["_id"]),
                    "reason": "missing_or_orphaned_flat_id",
                })

    ambiguous_ids_by_col: Dict[str, set] = {}
    for amb in report["ambiguous_records"]:
        ambiguous_ids_by_col.setdefault(amb["collection"], set()).add(ObjectId(amb["id"]))

    # 3. Count and backfill society_id per collection (skipping ambiguous records)
    for col_name in TENANT_COLLECTIONS:
        col = getattr(db, col_name)
        before_total = await col.count_documents({})
        missing_filter: Dict[str, Any] = {"society_id": {"$exists": False}}
        if col_name in ambiguous_ids_by_col:
            missing_filter["_id"] = {"$nin": list(ambiguous_ids_by_col[col_name])}
        pending_count = await col.count_documents(missing_filter)

        updated_count = 0
        if not dry_run and pending_count > 0:
            upd = await col.update_many(missing_filter, {"$set": {"society_id": society_id}})
            updated_count = upd.modified_count

        after_total = await col.count_documents({})
        report["collections"][col_name] = {
            "before_total": before_total,
            "after_total": after_total,
            "pending_backfill": pending_count,
            "updated": updated_count if not dry_run else 0,
        }

    # 4. Migrate counters to society-scoped IDs without resetting seq
    counters = await db.counters.find({}).to_list(length=1000)
    for c in counters:
        cid = str(c["_id"])
        if ":" in cid:
            report["counters"]["skipped_already_scoped"] += 1
            continue
        if not (cid.startswith("bill_") or cid.startswith("receipt_") or cid.startswith("voucher_")):
            report["counters"]["ambiguous"].append({"id": cid, "reason": "unrecognized_counter_prefix"})
            continue
        scoped_id = f"{str(society_id)}:{cid}"
        existing_scoped = await db.counters.find_one({"_id": scoped_id})
        if existing_scoped:
            report["counters"]["skipped_already_scoped"] += 1
            continue
        report["counters"]["migrated"] += 1
        if not dry_run:
            await db.counters.insert_one({
                "_id": scoped_id,
                "society_id": society_id,
                "seq": c.get("seq", 0),
                "updated_at": c.get("updated_at", now),
            })

    # 5. Ensure compound society_id indexes (never drops legacy indexes)
    if not dry_run:
        await ensure_indexes(db)
        report["indexes_ensured"] = True

    return report


async def drop_legacy_global_indexes(
    db: AsyncDatabase,
    *,
    dry_run: bool = True,
    approved: bool = False,
) -> Dict[str, Any]:
    """Explicitly gated step to drop legacy single-society unique indexes after backfill verification."""
    if not dry_run and not approved:
        raise RuntimeError("Refusing to drop legacy global indexes without approved=True.")
    dropped: List[str] = []
    skipped: List[str] = []
    for col_name, idx_names in LEGACY_GLOBAL_INDEXES.items():
        col = getattr(db, col_name)
        existing = await col.index_information()
        for idx_name in idx_names:
            if idx_name in existing:
                if not dry_run and approved:
                    await col.drop_index(idx_name)
                dropped.append(f"{col_name}.{idx_name}")
            else:
                skipped.append(f"{col_name}.{idx_name}")
    return {"dry_run": dry_run, "approved": approved, "dropped": dropped, "skipped": skipped}


def _main() -> None:
    parser = argparse.ArgumentParser(description="SocietyDesk m001 multi-society migration")
    parser.add_argument("--apply", action="store_true", help="Apply writes (default is dry-run)")
    parser.add_argument("--society-code", default="default")
    parser.add_argument("--society-name", default="Default Housing Society")
    args = parser.parse_args()

    from app.db.client import close_db, connect_db

    async def _run():
        db = await connect_db()
        try:
            res = await run_m001_migration(
                db,
                dry_run=not args.apply,
                society_code=args.society_code,
                society_name=args.society_name,
            )
            import json
            print(json.dumps(res, indent=2, default=str))
        finally:
            await close_db()

    asyncio.run(_run())


if __name__ == "__main__":
    _main()
