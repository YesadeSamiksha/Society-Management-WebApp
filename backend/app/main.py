import hmac
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from urllib.parse import urlsplit
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.api.v1.router import api_router
from app.core.config import get_settings
from app.core.logging import configure_logging
from app.core.rbac import ROLE_SOCIETY_ADMIN
from app.core.security import hash_password
from app.db.client import close_db, connect_db
from app.db.decimal_utils import to_decimal128
from app.db.indexes import ensure_indexes
from app.services.society_service import ensure_default_society

_MUTATING_METHODS = frozenset({"POST", "PUT", "PATCH", "DELETE"})


async def _bootstrap_defaults(db) -> None:
    settings = get_settings()
    now = datetime.now(timezone.utc)

    default_society = await ensure_default_society(db)
    default_society_id = default_society["_id"]

    if not await db.admin_users.find_one({"username": settings.ADMIN_USERNAME}):
        await db.admin_users.insert_one({
            "username": settings.ADMIN_USERNAME,
            "password_hash": hash_password(settings.ADMIN_PASSWORD),
            "society_id": default_society_id,
            "is_active": True,
            "last_login_at": None,
            "created_at": now,
        })

    if not await db.users.find_one({"username": settings.ADMIN_USERNAME, "society_id": default_society_id}):
        await db.users.insert_one({
            "username": settings.ADMIN_USERNAME,
            "email": None,
            "full_name": "Society Administrator",
            "password_hash": hash_password(settings.ADMIN_PASSWORD),
            "society_id": default_society_id,
            "role": ROLE_SOCIETY_ADMIN,
            "flat_ids": [],
            "is_active": True,
            "last_login_at": None,
            "created_at": now,
            "updated_at": now,
        })

    if not await db.billing_settings.find_one({"code": "default"}):
        await db.billing_settings.insert_one({
            "code": "default",
            "society_id": default_society_id,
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


def _extract_origin(header_val: str) -> str:
    parsed = urlsplit(header_val.strip())
    if parsed.scheme and parsed.netloc:
        return f"{parsed.scheme}://{parsed.netloc}".rstrip("/")
    return ""


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(title=settings.APP_NAME, lifespan=lifespan)

    @app.middleware("http")
    async def security_and_proxy_middleware(request: Request, call_next):
        cfg = get_settings()
        path = request.url.path

        # 1. Verify X-Proxy-Secret on API routes outside local development when configured
        if (
            path.startswith("/api/v1")
            and cfg.APP_ENV.strip().lower() != "development"
            and cfg.PROXY_SECRET
        ):
            provided_secret = request.headers.get("x-proxy-secret", "")
            if not hmac.compare_digest(provided_secret, cfg.PROXY_SECRET):
                return JSONResponse(status_code=403, content={"detail": "Forbidden"})

        # 2. Exact Origin / Referer validation on mutating API requests
        if path.startswith("/api/v1") and request.method.upper() in _MUTATING_METHODS:
            allowed_origins = {o.rstrip("/") for o in cfg.cors_origins_list}
            origin_hdr = request.headers.get("origin")
            referer_hdr = request.headers.get("referer")
            request_origin = _extract_origin(origin_hdr or referer_hdr or "")

            if origin_hdr or referer_hdr:
                if request_origin not in allowed_origins:
                    return JSONResponse(status_code=403, content={"detail": "Origin not allowed"})
            elif cfg.APP_ENV.strip().lower() == "production":
                # In production, login/logout and cookie-authenticated mutations must carry Origin/Referer
                has_cookie = bool(
                    request.cookies.get("__Host-access_token")
                    or request.cookies.get("access_token")
                )
                if path in ("/api/v1/auth/login", "/api/v1/auth/logout") or has_cookie:
                    return JSONResponse(status_code=403, content={"detail": "Origin header required"})

        response = await call_next(request)

        # 3. Security & anti-caching headers
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
        response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
        response.headers["Content-Security-Policy"] = "default-src 'none'; frame-ancestors 'none'"
        if cfg.cookie_secure:
            response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
        if path.startswith("/api/v1"):
            response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, private"
            response.headers["Pragma"] = "no-cache"
        return response

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins_list,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type", "X-CSRF-Token"],
    )
    app.include_router(api_router)

    @app.get("/health")
    async def health():
        return {"status": "ok"}

    return app


app = create_app()
