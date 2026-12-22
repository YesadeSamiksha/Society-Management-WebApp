from datetime import datetime, timezone
from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.security import OAuth2PasswordRequestForm

from app.core.security import create_access_token, get_current_admin, verify_password
from app.db.client import get_db

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/login")
async def login(form_data: OAuth2PasswordRequestForm = Depends()):
    db = get_db()
    admin = await db.admin_users.find_one({"username": form_data.username, "is_active": True})
    if not admin or not verify_password(form_data.password, admin["password_hash"]):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Incorrect username or password",
        )
    await db.admin_users.update_one(
        {"_id": admin["_id"]},
        {"$set": {"last_login_at": datetime.now(timezone.utc)}},
    )
    token = create_access_token(subject=admin["username"])
    return {"access_token": token, "token_type": "bearer"}


@router.get("/me")
async def me(username: str = Depends(get_current_admin)):
    return {"username": username, "role": "single_admin"}
