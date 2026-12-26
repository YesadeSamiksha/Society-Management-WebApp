import hashlib
import hmac
import uuid
from datetime import datetime, timedelta, timezone
from typing import Optional
from fastapi import Depends, HTTPException, Request, status
from fastapi.security import OAuth2PasswordBearer
from jose import JWTError, jwt
from passlib.context import CryptContext

from app.core.config import get_settings
from app.db.client import get_db

pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")
oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/api/v1/auth/login", auto_error=False)

_MUTATING_METHODS = frozenset({"POST", "PUT", "PATCH", "DELETE"})


def verify_password(plain_password: str, hashed_password: str) -> bool:
    return pwd_context.verify(plain_password, hashed_password)


def hash_password(password: str) -> str:
    return pwd_context.hash(password)


def create_access_token(subject: str, expires_minutes: Optional[int] = None) -> str:
    settings = get_settings()
    expire = datetime.now(timezone.utc) + timedelta(
        minutes=expires_minutes or settings.ACCESS_TOKEN_EXPIRE_MINUTES
    )
    payload = {
        "sub": subject,
        "exp": expire,
        "jti": uuid.uuid4().hex,
    }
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


async def get_current_admin(
    request: Request,
    bearer_token: Optional[str] = Depends(oauth2_scheme),
) -> str:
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

    # Check server-side token revocation if DB client is initialized
    try:
        db = get_db()
    except RuntimeError:
        db = None
    if db is not None and hasattr(db, "revoked_tokens"):
        revoked = await db.revoked_tokens.find_one({"jti": jti})
        if revoked is not None:
            raise credentials_exception

    # Enforce CSRF token for cookie-authenticated state-changing requests
    if used_cookie and request.method.upper() in _MUTATING_METHODS:
        csrf_header = request.headers.get("x-csrf-token", "")
        if not verify_csrf_token(csrf_header, jti):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Invalid or missing CSRF token",
            )

    request.state.auth_jti = jti
    request.state.auth_exp = payload.get("exp")
    request.state.auth_via_cookie = used_cookie
    return username
