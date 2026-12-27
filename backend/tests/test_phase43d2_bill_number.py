from bson import ObjectId
import pytest

from app.db.migrations.m001_multi_society_foundation import (
    check_bill_number_index_readiness,
    drop_legacy_global_indexes,
)


class _FakeCursor:
    def __init__(self, docs):
        self._docs = docs

    async def to_list(self, length=None):
        return list(self._docs)


class _FakeCollection:
    def __init__(self, docs=None, indexes=None):
        self.docs = list(docs or [])
        self.indexes = dict(indexes or {"_id_": {}})
        self.dropped = []

    def find(self, filt, proj=None):
        if filt == {"society_id": {"$exists": False}}:
            matched = [d for d in self.docs if "society_id" not in d]
            return _FakeCursor(matched)
        return _FakeCursor([])

    def aggregate(self, pipeline):
        groups = {}
        for d in self.docs:
            if "society_id" not in d:
                continue
            key = (d["society_id"], d.get("bill_number"))
            groups.setdefault(key, []).append(d["_id"])
        dups = [
            {
                "_id": {"society_id": k[0], "bill_number": k[1]},
                "bill_ids": ids,
                "count": len(ids),
            }
            for k, ids in groups.items()
            if len(ids) > 1
        ]
        return _FakeCursor(dups)

    async def index_information(self):
        return dict(self.indexes)

    async def drop_index(self, name):
        self.dropped.append(name)
        self.indexes.pop(name, None)


class _FakeDB:
    def __init__(self, bills_col):
        self.bills = bills_col
        self.flats = _FakeCollection()
        self.receipts = _FakeCollection()
        self.billing_settings = _FakeCollection()
        self.admin_users = _FakeCollection()


@pytest.mark.asyncio
async def test_bill_number_readiness_detects_missing_society_and_duplicates_and_blocks_drop():
    soc_a = ObjectId()
    b1, b2, b3 = ObjectId(), ObjectId(), ObjectId()
    bills_col = _FakeCollection(
        docs=[
            {"_id": b1, "society_id": soc_a, "bill_number": "2604001"},
            {"_id": b2, "society_id": soc_a, "bill_number": "2604001"},
            {"_id": b3, "bill_number": "2603001"},
        ],
        indexes={"_id_": {}, "bill_number_1": {}, "uniq_society_bill_number": {}},
    )
    db = _FakeDB(bills_col)

    readiness = await check_bill_number_index_readiness(db)
    assert readiness["missing_society_id_count"] == 1
    assert readiness["missing_society_id_records"] == [{"id": str(b3), "bill_number": "2603001"}]
    assert readiness["duplicate_count"] == 1
    assert readiness["duplicate_records"][0]["bill_number"] == "2604001"
    assert readiness["safe_to_replace_index"] is False

    # Dry-run never drops
    dry_res = await drop_legacy_global_indexes(db, dry_run=True, approved=True)
    assert dry_res["dry_run"] is True
    assert "bills.bill_number_1" not in bills_col.dropped

    # Approved apply must refuse when unsafe
    with pytest.raises(RuntimeError, match="Refusing to drop bills.bill_number_1"):
        await drop_legacy_global_indexes(db, dry_run=False, approved=True)
    assert bills_col.dropped == []


@pytest.mark.asyncio
async def test_bill_number_readiness_passes_when_clean():
    soc_a = ObjectId()
    soc_b = ObjectId()
    bills_col = _FakeCollection(
        docs=[
            {"_id": ObjectId(), "society_id": soc_a, "bill_number": "2604001"},
            {"_id": ObjectId(), "society_id": soc_b, "bill_number": "2604001"},
        ],
        indexes={"_id_": {}, "uniq_society_bill_number": {}},
    )
    db = _FakeDB(bills_col)

    readiness = await check_bill_number_index_readiness(db)
    assert readiness["missing_society_id_count"] == 0
    assert readiness["duplicate_count"] == 0
    assert readiness["safe_to_replace_index"] is True
