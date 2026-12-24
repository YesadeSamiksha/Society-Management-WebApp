import ipaddress
from datetime import datetime, timedelta, timezone
from fastapi import Request
from pymongo import ReturnDocument
from pymongo.asynchronous.database import AsyncDatabase
from pymongo.errors import DuplicateKeyError

from app.core.config import get_settings


def get_client_ip(request: Request) -> str:
    """
    Extract client IP safely.
    Only consult X-Forwarded-For when TRUST_PROXY_HEADERS=True; while False (default),
    always use request.client.host and ignore forwarded headers.
    """
    settings = get_settings()
    if settings.TRUST_PROXY_HEADERS:
        xff = request.headers.get("x-forwarded-for", "")
        parts = [p.strip() for p in xff.split(",") if p.strip()]
        for candidate in reversed(parts):
            try:
                ipaddress.ip_address(candidate)
                return candidate
            except ValueError:
                continue
    if request.client and request.client.host:
        return request.client.host
    return "unknown"


def _ensure_utc(dt: datetime | None) -> datetime | None:
    if dt is not None and dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt


async def reserve_login_attempt(db: AsyncDatabase, key: str) -> int | None:
    """
    Atomically reserve one login attempt for `key` within the configured window.
    Returns None if the attempt is admitted (counter incremented or initialized to 1),
    or Retry-After seconds (>= 1) if the max attempt limit has been reached.
    """
    settings = get_settings()
    max_attempts = settings.LOGIN_RATE_LIMIT_MAX_ATTEMPTS
    window_seconds = settings.LOGIN_RATE_LIMIT_WINDOW_SECONDS

    for _ in range(3):
        now_utc = datetime.now(timezone.utc)
        window_end = now_utc + timedelta(seconds=window_seconds)

        # Clear any expired record that MongoDB's background TTL reaper hasn't swept yet
        await db.login_rate_limits.delete_many({"key": key, "expires_at": {"$lte": now_utc}})

        # 1. Atomically increment an active, under-limit window
        doc = await db.login_rate_limits.find_one_and_update(
            {"key": key, "attempts": {"$lt": max_attempts}, "expires_at": {"$gt": now_utc}},
            {"$inc": {"attempts": 1}},
            return_document=ReturnDocument.AFTER,
        )
        if doc is not None:
            return None

        # 2. No active under-limit doc matched: attempt atomic creation of a new window
        try:
            await db.login_rate_limits.insert_one({
                "key": key,
                "attempts": 1,
                "expires_at": window_end,
                "created_at": now_utc,
            })
            return None
        except DuplicateKeyError:
            # Another concurrent request won the insert, or an expired doc was not yet deleted
            doc = await db.login_rate_limits.find_one_and_update(
                {"key": key, "attempts": {"$lt": max_attempts}, "expires_at": {"$gt": now_utc}},
                {"$inc": {"attempts": 1}},
                return_document=ReturnDocument.AFTER,
            )
            if doc is not None:
                return None

            existing = await db.login_rate_limits.find_one({"key": key})
            if existing is None:
                continue
            expires_at = _ensure_utc(existing.get("expires_at"))
            if expires_at is None or expires_at <= now_utc:
                continue
            if int(existing.get("attempts", 0)) >= max_attempts:
                return max(1, int((expires_at - now_utc).total_seconds()))

    return window_seconds


async def reset_login_rate_limit(db: AsyncDatabase, key: str) -> None:
    """Clear failed login counter on successful authentication."""
    await db.login_rate_limits.delete_one({"key": key})
