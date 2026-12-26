from datetime import datetime, timezone
from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from fastapi.security import OAuth2PasswordRequestForm
from jose import jwt
from pymongo.errors import DuplicateKeyError, PyMongoError

from app.core.config import get_settings
from app.core.security import (
    create_access_token,
    generate_csrf_token,
    get_current_admin,
    verify_password,
)
from app.db.client import get_db
from app.services.rate_limit_service import (
    get_client_ip,
    reserve_login_attempt,
    reset_login_rate_limit,
)

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/login")
async def login(
    request: Request,
    response: Response,
    form_data: OAuth2PasswordRequestForm = Depends(),
):
    db = get_db()
    settings = get_settings()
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
    claims = jwt.get_unverified_claims(token)
    jti = claims["jti"]
    csrf_token = generate_csrf_token(jti)

    response.set_cookie(
        key=settings.auth_cookie_name,
        value=token,
        httponly=True,
        secure=settings.cookie_secure,
        samesite="lax",
        path="/",
        max_age=settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60,
    )
    return {"access_token": token, "token_type": "bearer", "csrf_token": csrf_token}


@router.get("/me")
async def me(request: Request, username: str = Depends(get_current_admin)):
    jti = getattr(request.state, "auth_jti", "")
    csrf_token = generate_csrf_token(jti) if jti else ""
    return {"username": username, "role": "single_admin", "csrf_token": csrf_token}


@router.post("/logout")
async def logout(
    request: Request,
    response: Response,
    _username: str = Depends(get_current_admin),
):
    db = get_db()
    settings = get_settings()
    jti = getattr(request.state, "auth_jti", None)
    exp = getattr(request.state, "auth_exp", None)

    if jti and hasattr(db, "revoked_tokens"):
        if isinstance(exp, (int, float)):
            expires_at = datetime.fromtimestamp(exp, tz=timezone.utc)
        else:
            expires_at = datetime.now(timezone.utc)
        try:
            await db.revoked_tokens.insert_one({"jti": jti, "expires_at": expires_at})
        except DuplicateKeyError:
            pass

    for name in ("__Host-access_token", "access_token"):
        response.delete_cookie(
            key=name,
            path="/",
            httponly=True,
            samesite="lax",
            secure=settings.cookie_secure,
        )
    return {"status": "logged_out"}
