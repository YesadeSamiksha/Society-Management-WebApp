from contextlib import asynccontextmanager
from datetime import datetime, timezone
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.v1.router import api_router
from app.core.config import get_settings
from app.core.logging import configure_logging
from app.core.security import hash_password
from app.db.client import close_db, connect_db
from app.db.decimal_utils import to_decimal128
from app.db.indexes import ensure_indexes


async def _bootstrap_defaults(db) -> None:
    settings = get_settings()
    now = datetime.now(timezone.utc)

    if not await db.admin_users.find_one({"username": settings.ADMIN_USERNAME}):
        await db.admin_users.insert_one({
            "username": settings.ADMIN_USERNAME,
            "password_hash": hash_password(settings.ADMIN_PASSWORD),
            "is_active": True,
            "last_login_at": None,
            "created_at": now,
        })

    if not await db.billing_settings.find_one({"code": "default"}):
        await db.billing_settings.insert_one({
            "code": "default",
            "allocation_mode": "MANUAL",
            "policy_version": 1,
            "annual_interest_rate": to_decimal128("0.12"),
            "day_count_basis": 360,
            "grace_period_days": 30,
            "approaching_due_days": 5,
            "updated_at": now,
        })


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()
    settings.validate_production_settings()
    configure_logging(settings.LOG_LEVEL)
    db = await connect_db()
    await ensure_indexes(db)
    await _bootstrap_defaults(db)
    yield
    await close_db()


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(title=settings.APP_NAME, lifespan=lifespan)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins_list,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.include_router(api_router)

    @app.get("/health")
    async def health():
        return {"status": "ok"}

    return app


app = create_app()
