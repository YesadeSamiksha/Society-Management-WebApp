import os
import uuid
import pytest
from pymongo import AsyncMongoClient
from pymongo.read_concern import ReadConcern
from pymongo.write_concern import WriteConcern

from app.core.config import get_settings
from app.db import client as db_client_mod
from app.db.indexes import ensure_indexes

REQUIRED_TEST_DB = "society_management_test"


def pytest_collection_modifyitems(config, items):
    """Skip all integration tests unless RUN_MONGO_INTEGRATION=1 is explicitly set."""
    if os.getenv("RUN_MONGO_INTEGRATION") == "1":
        return
    skip_marker = pytest.mark.skip(
        reason="Opt-in MongoDB integration tests skipped (set RUN_MONGO_INTEGRATION=1 to run)."
    )
    for item in items:
        if "integration" in str(item.fspath):
            item.add_marker(skip_marker)


@pytest.fixture
async def mongo_test_db():
    """
    Isolated MongoDB Atlas integration fixture with hard safety guards:
    - Requires RUN_MONGO_INTEGRATION == "1"
    - Requires MONGODB_URI to be set
    - Requires target DB name to equal exactly "society_management_test"
    - Never calls drop_database() or drops collections
    - Cleans up only records created by this test run
    """
    if os.getenv("RUN_MONGO_INTEGRATION") != "1":
        pytest.skip("RUN_MONGO_INTEGRATION=1 is required.")

    get_settings.cache_clear()
    settings = get_settings()

    if not settings.MONGODB_URI or "<user>" in settings.MONGODB_URI:
        pytest.fail("MONGODB_URI is missing or contains placeholder credentials.")

    target_db_name = os.getenv("MONGODB_TEST_DB_NAME", settings.MONGODB_TEST_DB_NAME)
    if target_db_name != REQUIRED_TEST_DB:
        pytest.fail(
            f"Safety guard rejected database '{target_db_name}'. "
            f"Integration tests may only run against '{REQUIRED_TEST_DB}'."
        )

    client = AsyncMongoClient(settings.MONGODB_URI)
    db = client.get_database(
        target_db_name,
        read_concern=ReadConcern("majority"),
        write_concern=WriteConcern("majority"),
    )
    assert db.name == REQUIRED_TEST_DB

    await db.command("ping")
    await ensure_indexes(db)

    # Wire app.db.client to use this isolated test client & test DB
    prev_client = db_client_mod._client
    prev_db_name = settings.MONGODB_DB_NAME
    db_client_mod._client = client
    settings.MONGODB_DB_NAME = REQUIRED_TEST_DB

    run_tag = f"itest_{uuid.uuid4().hex[:10]}"
    tracked_ids: dict[str, list] = {
        "flats": [],
        "residents": [],
        "bills": [],
        "bill_distributions": [],
        "interest_ledger": [],
        "payments": [],
        "payment_allocations": [],
        "receipts": [],
        "audit_logs": [],
        "counters": [],
    }

    try:
        yield db, client, run_tag, tracked_ids
    finally:
        assert db.name == REQUIRED_TEST_DB
        for coll_name, ids in tracked_ids.items():
            if ids:
                await db[coll_name].delete_many({"_id": {"$in": ids}})
        db_client_mod._client = prev_client
        settings.MONGODB_DB_NAME = prev_db_name
        get_settings.cache_clear()
        await client.close()
