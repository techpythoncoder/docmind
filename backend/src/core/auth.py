"""
CONCEPT — JWT Authentication + RBAC
─────────────────────────────────────────────────────────────────────────────
Flow:
  POST /api/v1/auth/register  →  returns JWT
  POST /api/v1/auth/login     →  returns JWT
  All protected routes        →  Authorization: Bearer <jwt>

JWT payload:  { sub: user_id, username, role, exp }

RBAC Roles:
  admin   → ingest + query all users' docs + manage users
  user    → ingest + query own docs only
  viewer  → query own docs only (no ingest)

Permission matrix:
  permission      admin   user    viewer
  ──────────────────────────────────────
  ingest          ✓       ✓       ✗
  query           ✓       ✓       ✓
  query_all       ✓       ✗       ✗  (skip user_id filter)
  manage_users    ✓       ✗       ✗

First registered user auto-becomes admin.
"""
from datetime import datetime, timedelta, timezone
from enum import Enum

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
import bcrypt
from jose import JWTError, jwt
from pydantic import BaseModel

from src.core.config import settings

# ── Role definitions ──────────────────────────────────────────────────────────

class Role(str, Enum):
    ADMIN = "admin"
    USER = "user"
    VIEWER = "viewer"


ROLE_PERMISSIONS: dict[Role, set[str]] = {
    Role.ADMIN:  {"ingest", "query", "query_all", "manage_users"},
    Role.USER:   {"ingest", "query"},
    Role.VIEWER: {"query"},
}

# ── Crypto ────────────────────────────────────────────────────────────────────

_bearer = HTTPBearer(auto_error=True)


def hash_password(plain: str) -> str:
    return bcrypt.hashpw(plain.encode(), bcrypt.gensalt()).decode()


def verify_password(plain: str, hashed: str) -> bool:
    return bcrypt.checkpw(plain.encode(), hashed.encode())


def create_access_token(user_id: str, username: str, role: str) -> str:
    expire = datetime.now(timezone.utc) + timedelta(minutes=settings.JWT_EXPIRE_MINUTES)
    return jwt.encode(
        {"sub": user_id, "username": username, "role": role, "exp": expire},
        settings.JWT_SECRET_KEY,
        algorithm=settings.JWT_ALGORITHM,
    )


def create_2fa_pending_token(user_id: str) -> str:
    """5-minute token issued when password is correct but 2FA code is still needed."""
    expire = datetime.now(timezone.utc) + timedelta(minutes=5)
    return jwt.encode(
        {"sub": user_id, "type": "2fa_pending", "exp": expire},
        settings.JWT_SECRET_KEY,
        algorithm=settings.JWT_ALGORITHM,
    )


def verify_2fa_pending_token(token: str) -> str:
    """Returns user_id, raises 401 if token is invalid/expired/wrong type."""
    try:
        payload = jwt.decode(token, settings.JWT_SECRET_KEY, algorithms=[settings.JWT_ALGORITHM])
        if payload.get("type") != "2fa_pending":
            raise ValueError("Not a 2FA pending token")
        user_id: str = payload.get("sub", "")
        if not user_id:
            raise ValueError("Missing sub")
        return user_id
    except (JWTError, ValueError):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired 2FA session — please log in again",
        )

# ── Current user model ────────────────────────────────────────────────────────

class CurrentUser(BaseModel):
    user_id: str
    username: str
    role: Role

    def can(self, permission: str) -> bool:
        return permission in ROLE_PERMISSIONS.get(self.role, set())

    @property
    def is_admin(self) -> bool:
        return self.role == Role.ADMIN

# ── FastAPI dependencies ──────────────────────────────────────────────────────

async def get_current_user(
    credentials: HTTPAuthorizationCredentials = Depends(_bearer),
) -> CurrentUser:
    """Validates JWT and returns the current user. Raises 401 on failure."""
    try:
        payload = jwt.decode(
            credentials.credentials,
            settings.JWT_SECRET_KEY,
            algorithms=[settings.JWT_ALGORITHM],
        )
        user_id: str = payload.get("sub", "")
        username: str = payload.get("username", "")
        role: str = payload.get("role", "user")
        if not user_id:
            raise ValueError("Missing sub in token")
        return CurrentUser(user_id=user_id, username=username, role=Role(role))
    except (JWTError, ValueError):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired token",
            headers={"WWW-Authenticate": "Bearer"},
        )


def require_permission(permission: str):
    """Dependency factory: checks user role has the given permission."""
    async def _check(user: CurrentUser = Depends(get_current_user)) -> CurrentUser:
        if not user.can(permission):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Role '{user.role}' does not have permission '{permission}'",
            )
        return user
    return _check


# Convenience dependencies used in route handlers
require_ingest = require_permission("ingest")
require_query  = require_permission("query")
require_admin  = require_permission("manage_users")
