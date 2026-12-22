from typing import Optional
from pymongo import AsyncMongoClient
from pymongo.asynchronous.database import AsyncDatabase
from pymongo.read_concern import ReadConcern
from pymongo.write_concern import WriteConcern

from app.core.config import get_settings

_client: Optional[AsyncMongoClient] = None


async def connect_db() -> AsyncDatabase:
    global _client
    settings = get_settings()
    _client = AsyncMongoClient(settings.MONGODB_URI)
    db = _client.get_database(
        settings.MONGODB_DB_NAME,
        read_concern=ReadConcern("majority"),
        write_concern=WriteConcern("majority"),
    )
    await db.command("ping")
    return db


async def close_db() -> None:
    global _client
    if _client is not None:
        await _client.close()
        _client = None


def get_client() -> AsyncMongoClient:
    if _client is None:
        raise RuntimeError("MongoDB client is not initialized.")
    return _client


def get_db() -> AsyncDatabase:
    settings = get_settings()
    return get_client().get_database(
        settings.MONGODB_DB_NAME,
        read_concern=ReadConcern("majority"),
        write_concern=WriteConcern("majority"),
    )
