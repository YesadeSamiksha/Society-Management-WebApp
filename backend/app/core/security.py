import hashlib
import hmac
import uuid
from datetime import datetime, timedelta, timezone
from typing import Iterable, Optional
from bson import ObjectId
from fastapi import Depends, HTTPException, Request, status
from fastapi.security import OAuth2PasswordBearer
from jose import JWTError, jwt
from passlib.context import CryptContext

from app.core.config import get_settings
from app.core.rbac import (
    ROLE_PLATFORM_ADMIN,
    ROLE_RESIDENT,
    ROLE_SOCIETY_ADMIN,
    AuthContext,
    permissions_for_role,
)
from app.db.client import get_db

pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")
oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/api/v1/auth/login", auto_error=False)

_MUTATING_METHODS = frozenset({"POST", "PUT", "PATCH", "DELETE"})


def verify_password(plain_password: str, hashed_password: str) -> bool:
    return pwd_context.verify(plain_password, hashed_password)


def hash_password(password: str) -> str:
    return pwd_context.hash(password)


def create_access_token(
    subject: str,
    expires_minutes: Optional[int] = None,
    *,
    user_id: Optional[str] = None,
    society_id: Optional[str] = None,
    role: Optional[str] = None,
    flat_ids: Optional[Iterable[str]] = None,
) -> str:
    settings = get_settings()
    expire = datetime.now(timezone.utc) + timedelta(
        minutes=expires_minutes or settings.ACCESS_TOKEN_EXPIRE_MINUTES
    )
    payload: dict = {
        "sub": subject,
        "exp": expire,
        "jti": uuid.uuid4().hex,
    }
    if user_id:
        payload["uid"] = user_id
    if society_id:
        payload["society_id"] = society_id
    if role:
        payload["role"] = role
    if flat_ids is not None:
        payload["flat_ids"] = list(flat_ids)
    return jwt.encode(payload, settings.SECRET_KEY, algorithm=settings.ALGORITHM)


def generate_csrf_token(jti: str) -> str:
    settings = get_settings()
    return hmac.new(
        settings.SECRET_KEY.encode("utf-8"),
        f"csrf:{jti}".encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()


def verify_csrf_token(token: str, jti: str) -> bool:
    if not token or not jti:
        return False
    expected = generate_csrf_token(jti)
    return hmac.compare_digest(token, expected)


async def get_current_auth_context(
    request: Request,
    bearer_token: Optional[str] = Depends(oauth2_scheme),
) -> AuthContext:
    settings = get_settings()
    credentials_exception = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Invalid or expired authentication credentials",
        headers={"WWW-Authenticate": "Bearer"},
    )

    cookie_token = (
        request.cookies.get("__Host-access_token")
        or request.cookies.get("access_token")
    )
    token = cookie_token or bearer_token
    used_cookie = bool(cookie_token and token == cookie_token)

    if not token:
        raise credentials_exception

    try:
        payload = jwt.decode(token, settings.SECRET_KEY, algorithms=[settings.ALGORITHM])
        username: Optional[str] = payload.get("sub")
        jti: Optional[str] = payload.get("jti")
        if not username or not jti:
            raise credentials_exception
    except JWTError:
        raise credentials_exception

    try:
        db = get_db()
    except RuntimeError:
        db = None
    if db is not None and hasattr(db, "revoked_tokens"):
        revoked = await db.revoked_tokens.find_one({"jti": jti})
        if revoked is not None:
            raise credentials_exception

    if used_cookie and request.method.upper() in _MUTATING_METHODS:
        csrf_header = request.headers.get("x-csrf-token", "")
        if not verify_csrf_token(csrf_header, jti):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Invalid or missing CSRF token",
            )

    role = payload.get("role") or ROLE_SOCIETY_ADMIN
    raw_society_id = payload.get("society_id")
    society_oid: Optional[ObjectId] = None
    if raw_society_id and ObjectId.is_valid(str(raw_society_id)):
        society_oid = ObjectId(str(raw_society_id))
    elif role != ROLE_PLATFORM_ADMIN and db is not None and hasattr(db, "societies"):
        default_soc = await db.societies.find_one({"code": "default"})
        if default_soc and isinstance(default_soc.get("_id"), ObjectId):
            society_oid = default_soc["_id"]

    raw_flats = payload.get("flat_ids") or []
    flat_oids = tuple(ObjectId(str(fid)) for fid in raw_flats if ObjectId.is_valid(str(fid)))

    ctx = AuthContext(
        user_id=str(payload.get("uid") or username),
        username=username,
        role=role,
        permissions=permissions_for_role(role),
        society_id=society_oid,
        flat_ids=flat_oids,
    )

    request.state.auth_jti = jti
    request.state.auth_exp = payload.get("exp")
    request.state.auth_via_cookie = used_cookie
    request.state.auth_context = ctx
    return ctx


async def get_current_admin(
    ctx: AuthContext = Depends(get_current_auth_context),
) -> str:
    if ctx.is_resident:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Administrator access required",
        )
    return ctx.username


def require_permission(permission: str):
    async def _dependency(
        request: Request,
        bearer_token: Optional[str] = Depends(oauth2_scheme),
    ) -> AuthContext:
        override = request.app.dependency_overrides.get(get_current_admin)
        if override is not None:
            username = override()
            ctx = AuthContext(
                user_id=str(username),
                username=str(username),
                role=ROLE_SOCIETY_ADMIN,
                permissions=permissions_for_role(ROLE_SOCIETY_ADMIN),
            )
        else:
            ctx = await get_current_auth_context(request, bearer_token)
            try:
                db = get_db()
            except RuntimeError:
                db = None
            if (
                db is not None
                and hasattr(db, "societies")
                and not ctx.is_platform_admin
                and permission != "societies:create"
                and ctx.society_id is None
            ):
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="Society context required",
                )

        if not ctx.has_permission(permission):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Missing required permission: {permission}",
            )
        return ctx

    return _dependency


def assert_resident_flat_access(ctx: AuthContext, flat_id: ObjectId) -> None:
    if ctx.is_resident and flat_id not in ctx.flat_ids:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access denied for this flat unit",
        )
