"""
Auth endpoints — register, login, profile management, admin user list, 2FA.

POST  /api/v1/auth/register        → create account, returns JWT
POST  /api/v1/auth/login           → returns JWT (or 2FA pending token if 2FA enabled)
POST  /api/v1/auth/2fa/verify      → complete 2FA login → returns JWT
GET   /api/v1/auth/me              → full profile (presigned avatar URL included)
PATCH /api/v1/auth/me              → update first_name, last_name, username
POST  /api/v1/auth/me/avatar       → upload profile picture to B2
POST  /api/v1/auth/me/2fa/setup    → generate TOTP secret + QR URI (stores pending secret)
POST  /api/v1/auth/me/2fa/enable   → verify TOTP code then activate 2FA
POST  /api/v1/auth/me/2fa/disable  → verify TOTP code then deactivate 2FA
GET   /api/v1/auth/users           → list all users (admin only)
PATCH /api/v1/auth/users/{id}/role → change role (admin only)
"""
import pyotp
from fastapi import APIRouter, Depends, HTTPException, Request, UploadFile, File
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.auth import (
    CurrentUser, Role, create_access_token, create_2fa_pending_token, verify_2fa_pending_token,
    get_current_user, hash_password, require_admin, verify_password,
)
from src.core.config import settings
from src.core.rate_limit import client_ip, rate_limit
from src.storage.b2 import delete_file, generate_presigned_url, upload_file
from src.storage.postgres import User, get_db

router = APIRouter(prefix="/auth", tags=["Auth"])

_AVATAR_EXPIRES = 60 * 60 * 24 * 7  # 7-day presigned URL


# ── Helpers ───────────────────────────────────────────────────────────────────

async def _profile_dict(u: User) -> dict:
    """Serialize a User row to the profile response shape."""
    avatar_url = None
    if u.avatar_b2_key:
        try:
            avatar_url = await generate_presigned_url(u.avatar_b2_key, expires_in=_AVATAR_EXPIRES)
        except Exception:
            pass
    return {
        "user_id": u.id,
        "username": u.username,
        "email": u.email,
        "first_name": u.first_name,
        "last_name": u.last_name,
        "avatar_url": avatar_url,
        "role": u.role,
        "two_fa_enabled": bool(u.two_fa_enabled),
    }


# ── Request / Response schemas ────────────────────────────────────────────────

class RegisterRequest(BaseModel):
    email: str = Field(description="Used to log in")
    password: str = Field(min_length=6)
    username: str | None = Field(default=None, description="Display name; defaults to email prefix")
    first_name: str | None = None
    last_name: str | None = None


class LoginRequest(BaseModel):
    email: str
    password: str


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user_id: str
    username: str
    email: str | None
    role: str


class ProfileUpdateRequest(BaseModel):
    first_name: str | None = None
    last_name: str | None = None
    username: str | None = None


class RoleUpdateRequest(BaseModel):
    role: Role


class TwoFAVerifyRequest(BaseModel):
    temp_token: str
    code: str


class TwoFACodeRequest(BaseModel):
    code: str


# ── Endpoints ─────────────────────────────────────────────────────────────────

@router.post("/register", response_model=TokenResponse, summary="Create account")
async def register(request: RegisterRequest, http_request: Request, db: AsyncSession = Depends(get_db)):
    await rate_limit(f"rl:register:{client_ip(http_request)}", max_calls=5, window_seconds=3600)
    existing = (await db.execute(select(User).where(User.email == request.email))).scalar_one_or_none()
    if existing:
        raise HTTPException(status_code=400, detail="Email already registered")

    username = request.username or request.email.split("@")[0]

    count = (await db.execute(select(func.count()).select_from(User))).scalar()
    role = Role.ADMIN if count == 0 else Role.USER

    user = User(
        username=username,
        email=request.email,
        hashed_password=hash_password(request.password),
        role=role.value,
        first_name=request.first_name,
        last_name=request.last_name,
    )
    db.add(user)
    await db.commit()
    await db.refresh(user)

    token = create_access_token(user.id, user.username, user.role)
    return TokenResponse(
        access_token=token, user_id=user.id,
        username=user.username, email=user.email, role=user.role,
    )


@router.post("/login", summary="Login — returns JWT or 2FA pending token")
async def login(request: LoginRequest, http_request: Request, db: AsyncSession = Depends(get_db)):
    await rate_limit(f"rl:login:{client_ip(http_request)}", max_calls=10, window_seconds=900)
    user = (await db.execute(select(User).where(User.email == request.email))).scalar_one_or_none()
    if not user or not verify_password(request.password, user.hashed_password):
        raise HTTPException(status_code=401, detail="Invalid credentials")
    if not user.is_active:
        raise HTTPException(status_code=403, detail="Account is deactivated")

    if user.two_fa_enabled:
        temp_token = create_2fa_pending_token(user.id)
        return {"requires_2fa": True, "temp_token": temp_token}

    token = create_access_token(user.id, user.username, user.role)
    return {
        "requires_2fa": False,
        "access_token": token,
        "token_type": "bearer",
        "user_id": user.id,
        "username": user.username,
        "email": user.email,
        "role": user.role,
    }


@router.post("/2fa/verify", response_model=TokenResponse, summary="Complete 2FA login")
async def verify_2fa_login(request: TwoFAVerifyRequest, http_request: Request, db: AsyncSession = Depends(get_db)):
    await rate_limit(f"rl:2fa:{client_ip(http_request)}", max_calls=5, window_seconds=900)
    user_id = verify_2fa_pending_token(request.temp_token)
    user = (await db.execute(select(User).where(User.id == user_id))).scalar_one_or_none()
    if not user:
        raise HTTPException(status_code=401, detail="User not found")
    if not user.two_fa_enabled or not user.totp_secret:
        raise HTTPException(status_code=400, detail="2FA is not configured for this account")

    totp = pyotp.TOTP(user.totp_secret)
    if not totp.verify(request.code.strip(), valid_window=1):
        raise HTTPException(status_code=401, detail="Invalid code — check your authenticator app and try again")

    token = create_access_token(user.id, user.username, user.role)
    return TokenResponse(
        access_token=token, user_id=user.id,
        username=user.username, email=user.email, role=user.role,
    )


@router.get("/me", summary="Full profile of the current user")
async def me(user: CurrentUser = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    row = (await db.execute(select(User).where(User.id == user.user_id))).scalar_one_or_none()
    if not row:
        raise HTTPException(status_code=404, detail="User not found")
    return await _profile_dict(row)


@router.patch("/me", summary="Update display name")
async def update_me(
    body: ProfileUpdateRequest,
    user: CurrentUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    row = (await db.execute(select(User).where(User.id == user.user_id))).scalar_one_or_none()
    if not row:
        raise HTTPException(status_code=404, detail="User not found")

    if body.first_name is not None:
        row.first_name = body.first_name.strip() or None
    if body.last_name is not None:
        row.last_name = body.last_name.strip() or None
    if body.username is not None:
        new_username = body.username.strip()
        if new_username and new_username != row.username:
            clash = (await db.execute(select(User).where(User.username == new_username))).scalar_one_or_none()
            if clash:
                raise HTTPException(status_code=400, detail="Username already taken")
            row.username = new_username

    await db.commit()
    await db.refresh(row)
    return await _profile_dict(row)


@router.post("/me/avatar", summary="Upload profile picture")
async def upload_avatar(
    file: UploadFile = File(...),
    user: CurrentUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    if not settings.B2_KEY_ID:
        raise HTTPException(status_code=503, detail="File storage not configured")
    if not file.content_type or not file.content_type.startswith("image/"):
        raise HTTPException(status_code=400, detail="File must be an image (JPEG, PNG, WebP…)")

    data = await file.read()
    if len(data) > 5 * 1024 * 1024:
        raise HTTPException(status_code=400, detail="Image must be under 5 MB")

    ext = (file.filename or "jpg").rsplit(".", 1)[-1].lower()
    if ext not in {"jpg", "jpeg", "png", "webp", "gif"}:
        ext = "jpg"

    row = (await db.execute(select(User).where(User.id == user.user_id))).scalar_one_or_none()
    if not row:
        raise HTTPException(status_code=404, detail="User not found")

    if row.avatar_b2_key:
        try:
            await delete_file(row.avatar_b2_key)
        except Exception:
            pass

    key = await upload_file(user.user_id, f"_avatar.{ext}", data, file.content_type)
    row.avatar_b2_key = key
    await db.commit()

    avatar_url = await generate_presigned_url(key, expires_in=_AVATAR_EXPIRES)
    return {"avatar_url": avatar_url}


@router.post("/me/2fa/setup", summary="Generate TOTP secret and QR URI for setup")
async def setup_2fa(
    user: CurrentUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Generates a new TOTP secret and stores it as pending (two_fa_enabled stays False).
    The frontend must call /me/2fa/enable with a valid code to activate."""
    secret = pyotp.random_base32()
    totp = pyotp.TOTP(secret)
    uri = totp.provisioning_uri(name=user.username, issuer_name="DocMind")

    row = (await db.execute(select(User).where(User.id == user.user_id))).scalar_one_or_none()
    if not row:
        raise HTTPException(status_code=404, detail="User not found")
    row.totp_secret = secret
    row.two_fa_enabled = False
    await db.commit()

    return {"secret": secret, "otpauth_uri": uri}


@router.post("/me/2fa/enable", summary="Verify TOTP code and activate 2FA")
async def enable_2fa(
    request: TwoFACodeRequest,
    user: CurrentUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    row = (await db.execute(select(User).where(User.id == user.user_id))).scalar_one_or_none()
    if not row:
        raise HTTPException(status_code=404, detail="User not found")
    if not row.totp_secret:
        raise HTTPException(status_code=400, detail="Call /me/2fa/setup first to generate a secret")

    totp = pyotp.TOTP(row.totp_secret)
    if not totp.verify(request.code.strip(), valid_window=1):
        raise HTTPException(status_code=400, detail="Invalid code — make sure your authenticator app is synced")

    row.two_fa_enabled = True
    await db.commit()
    return {"two_fa_enabled": True}


@router.post("/me/2fa/disable", summary="Disable 2FA (requires current TOTP code)")
async def disable_2fa(
    request: TwoFACodeRequest,
    user: CurrentUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    row = (await db.execute(select(User).where(User.id == user.user_id))).scalar_one_or_none()
    if not row:
        raise HTTPException(status_code=404, detail="User not found")
    if not row.two_fa_enabled:
        raise HTTPException(status_code=400, detail="2FA is not enabled on this account")

    totp = pyotp.TOTP(row.totp_secret)
    if not totp.verify(request.code.strip(), valid_window=1):
        raise HTTPException(status_code=400, detail="Invalid code")

    row.two_fa_enabled = False
    row.totp_secret = None
    await db.commit()
    return {"two_fa_enabled": False}


@router.get("/users", summary="List all users (admin only)")
async def list_users(
    _admin: CurrentUser = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    users = (await db.execute(select(User).order_by(User.created_at))).scalars().all()
    return [
        {
            "user_id": u.id,
            "username": u.username,
            "email": u.email,
            "role": u.role,
            "is_active": u.is_active,
            "two_fa_enabled": bool(u.two_fa_enabled),
            "created_at": u.created_at,
        }
        for u in users
    ]


@router.patch("/users/{user_id}/role", summary="Update user role (admin only)")
async def update_role(
    user_id: str,
    body: RoleUpdateRequest,
    admin: CurrentUser = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    if user_id == admin.user_id:
        raise HTTPException(status_code=400, detail="Cannot change your own role")
    user = (await db.execute(select(User).where(User.id == user_id))).scalar_one_or_none()
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    user.role = body.role.value
    await db.commit()
    return {"user_id": user.id, "username": user.username, "role": user.role}
