from datetime import datetime, timezone
from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.security import OAuth2PasswordRequestForm
from pymongo.errors import PyMongoError

from app.core.security import create_access_token, get_current_admin, verify_password
from app.db.client import get_db
from app.services.rate_limit_service import (
    get_client_ip,
    reserve_login_attempt,
    reset_login_rate_limit,
)

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/login")
async def login(request: Request, form_data: OAuth2PasswordRequestForm = Depends()):
    db = get_db()
    rate_key = f"login:ip:{get_client_ip(request)}"
    try:
        retry_after = await reserve_login_attempt(db, rate_key)
    except PyMongoError:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Authentication service is temporarily unavailable.",
        )

    if retry_after is not None:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many failed login attempts. Please try again later.",
            headers={"Retry-After": str(retry_after)},
        )

    admin = await db.admin_users.find_one({"username": form_data.username, "is_active": True})
    if not admin or not verify_password(form_data.password, admin["password_hash"]):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Incorrect username or password",
        )

    await reset_login_rate_limit(db, rate_key)
    await db.admin_users.update_one(
        {"_id": admin["_id"]},
        {"$set": {"last_login_at": datetime.now(timezone.utc)}},
    )
    token = create_access_token(subject=admin["username"])
    return {"access_token": token, "token_type": "bearer"}


@router.get("/me")
async def me(username: str = Depends(get_current_admin)):
    return {"username": username, "role": "single_admin"}
