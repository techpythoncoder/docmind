"""
OAuth 2.0 — Google and GitHub.

Flow:
  GET /api/v1/auth/google           → redirect to Google consent screen
  GET /api/v1/auth/google/callback  → exchange code → find/create user → JWT → redirect to frontend
  GET /api/v1/auth/github           → redirect to GitHub consent screen
  GET /api/v1/auth/github/callback  → same

Users who sign in via OAuth get a randomly-generated unusable password so they
can never log in with email/password (they must always use the social button).
"""
import secrets

from authlib.integrations.starlette_client import OAuth
from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import RedirectResponse
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.requests import Request

from src.core.auth import Role, create_access_token, hash_password
from src.core.config import settings
from src.storage.postgres import User, get_db

router = APIRouter(prefix="/auth", tags=["OAuth"])

# ── Authlib OAuth client ──────────────────────────────────────────────────────

_oauth = OAuth()

if settings.GOOGLE_CLIENT_ID:
    _oauth.register(
        name="google",
        client_id=settings.GOOGLE_CLIENT_ID,
        client_secret=settings.GOOGLE_CLIENT_SECRET,
        server_metadata_url="https://accounts.google.com/.well-known/openid-configuration",
        client_kwargs={"scope": "openid email profile"},
    )

if settings.GITHUB_CLIENT_ID:
    _oauth.register(
        name="github",
        client_id=settings.GITHUB_CLIENT_ID,
        client_secret=settings.GITHUB_CLIENT_SECRET,
        access_token_url="https://github.com/login/oauth/access_token",
        authorize_url="https://github.com/login/oauth/authorize",
        api_base_url="https://api.github.com/",
        client_kwargs={"scope": "user:email"},
    )


# ── Shared helper ─────────────────────────────────────────────────────────────

async def _find_or_create_oauth_user(
    db: AsyncSession,
    email: str,
    full_name: str,
) -> User:
    """Return existing user by email, or create a new one for an OAuth sign-in."""
    row = (await db.execute(select(User).where(User.email == email))).scalar_one_or_none()
    if row:
        return row

    # Derive a unique username from the email prefix
    base = email.split("@")[0]
    username, n = base, 1
    while (await db.execute(select(User).where(User.username == username))).scalar_one_or_none():
        username = f"{base}{n}"
        n += 1

    parts = (full_name or "").split(" ", 1)
    first_name = parts[0].strip() or None
    last_name = (parts[1].strip() if len(parts) > 1 else None) or None

    count = (await db.execute(select(func.count()).select_from(User))).scalar()
    role = Role.ADMIN.value if count == 0 else Role.USER.value

    user = User(
        username=username,
        email=email,
        hashed_password=hash_password(secrets.token_urlsafe(32)),
        role=role,
        first_name=first_name,
        last_name=last_name,
    )
    db.add(user)
    await db.commit()
    await db.refresh(user)
    return user


def _redirect_with_token(user: User) -> RedirectResponse:
    token = create_access_token(user.id, user.username, user.role)
    return RedirectResponse(f"{settings.FRONTEND_URL}/?token={token}")


# ── Google ────────────────────────────────────────────────────────────────────

@router.get("/google", summary="Redirect to Google OAuth consent")
async def google_login(request: Request):
    if not settings.GOOGLE_CLIENT_ID:
        raise HTTPException(503, "Google OAuth is not configured")
    redirect_uri = f"{settings.BACKEND_URL}/api/v1/auth/google/callback"
    return await _oauth.google.authorize_redirect(request, redirect_uri)


@router.get("/google/callback", summary="Google OAuth callback")
async def google_callback(request: Request, db: AsyncSession = Depends(get_db)):
    try:
        token = await _oauth.google.authorize_access_token(request)
    except Exception:
        raise HTTPException(400, "Google OAuth failed — please try again")

    info = token.get("userinfo") or {}
    email = info.get("email")
    if not email:
        raise HTTPException(400, "Google did not return an email address")

    user = await _find_or_create_oauth_user(db, email, info.get("name", ""))
    return _redirect_with_token(user)


# ── GitHub ────────────────────────────────────────────────────────────────────

@router.get("/github", summary="Redirect to GitHub OAuth consent")
async def github_login(request: Request):
    if not settings.GITHUB_CLIENT_ID:
        raise HTTPException(503, "GitHub OAuth is not configured")
    redirect_uri = f"{settings.BACKEND_URL}/api/v1/auth/github/callback"
    return await _oauth.github.authorize_redirect(request, redirect_uri)


@router.get("/github/callback", summary="GitHub OAuth callback")
async def github_callback(request: Request, db: AsyncSession = Depends(get_db)):
    try:
        token = await _oauth.github.authorize_access_token(request)
    except Exception:
        raise HTTPException(400, "GitHub OAuth failed — please try again")

    # Primary user info
    resp = await _oauth.github.get("user", token=token)
    gh_user = resp.json()

    email: str | None = gh_user.get("email")

    # GitHub may hide the primary email — fetch from /user/emails
    if not email:
        emails_resp = await _oauth.github.get("user/emails", token=token)
        for entry in emails_resp.json():
            if entry.get("primary") and entry.get("verified"):
                email = entry["email"]
                break

    if not email:
        raise HTTPException(400, "GitHub did not return a verified email address")

    name = gh_user.get("name") or gh_user.get("login", "")
    user = await _find_or_create_oauth_user(db, email, name)
    return _redirect_with_token(user)
