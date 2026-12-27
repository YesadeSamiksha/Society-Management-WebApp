from datetime import datetime, timezone
from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status
from fastapi.security import OAuth2PasswordRequestForm
from jose import jwt
from pymongo.errors import DuplicateKeyError, PyMongoError

from app.core.config import get_settings
from app.core.rbac import ROLE_PLATFORM_ADMIN, ROLE_SOCIETY_ADMIN, AuthContext
from app.core.security import (
    create_access_token,
    generate_csrf_token,
    get_current_auth_context,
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
    society_code: Optional[str] = Query(default=None),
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

    user_doc = None
    user_col = None
    if hasattr(db, "users"):
        user_query: dict = {"username": form_data.username, "is_active": True}
        if society_code and hasattr(db, "societies"):
            soc = await db.societies.find_one({"code": society_code})
            if soc:
                user_query["society_id"] = soc["_id"]
        user_doc = await db.users.find_one(user_query)
        if user_doc:
            user_col = db.users

    if user_doc is None and hasattr(db, "admin_users"):
        user_doc = await db.admin_users.find_one({"username": form_data.username, "is_active": True})
        if user_doc:
            user_col = db.admin_users

    if not user_doc or not verify_password(form_data.password, user_doc["password_hash"]):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Incorrect username or password",
        )

    await reset_login_rate_limit(db, rate_key)
    if user_col is not None:
        await user_col.update_one(
            {"_id": user_doc["_id"]},
            {"$set": {"last_login_at": datetime.now(timezone.utc)}},
        )

    role = user_doc.get("role") or ROLE_SOCIETY_ADMIN
    society_id = str(user_doc["society_id"]) if user_doc.get("society_id") else None
    if society_id is None and role != ROLE_PLATFORM_ADMIN and hasattr(db, "societies"):
        default_soc = await db.societies.find_one({"code": "default"})
        if default_soc:
            society_id = str(default_soc["_id"])
    flat_ids = [str(fid) for fid in (user_doc.get("flat_ids") or [])]

    token = create_access_token(
        subject=user_doc["username"],
        user_id=str(user_doc["_id"]),
        society_id=society_id,
        role=role,
        flat_ids=flat_ids,
    )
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
    return {
        "access_token": token,
        "token_type": "bearer",
        "csrf_token": csrf_token,
        "role": role,
        "society_id": society_id,
    }


@router.get("/me")
async def me(request: Request, auth: AuthContext = Depends(get_current_auth_context)):
    jti = getattr(request.state, "auth_jti", "")
    csrf_token = generate_csrf_token(jti) if jti else ""
    return {
        "username": auth.username,
        "role": auth.role,
        "permissions": sorted(auth.permissions),
        "society_id": str(auth.society_id) if auth.society_id else None,
        "flat_ids": [str(f) for f in auth.flat_ids],
        "csrf_token": csrf_token,
    }


@router.post("/logout")
async def logout(
    request: Request,
    response: Response,
    _auth: AuthContext = Depends(get_current_auth_context),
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
