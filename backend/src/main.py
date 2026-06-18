"""
FLOW:
  uvicorn starts → lifespan runs startup code (DB tables, Qdrant collection)
  → FastAPI app registers all routes → ready to accept requests

Entry point: `uv run uvicorn src.main:app --reload`
"""
from contextlib import asynccontextmanager
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from starlette.middleware.sessions import SessionMiddleware
from loguru import logger
from sqlalchemy import select

from src.core.config import settings
from src.core.auth import hash_password, Role
from src.api.router import api_router
from src.storage.postgres import create_tables, async_session_maker, User
from src.retrieval.vector_store import QdrantStore


async def seed_admin():
    """Create the default admin account on startup if no admin exists."""
    async with async_session_maker() as db:
        existing = (await db.execute(
            select(User).where(User.role == Role.ADMIN.value)
        )).scalar_one_or_none()

        if existing:
            logger.info(f"Admin already exists: {existing.email}")
            return

        admin = User(
            username="admin",
            email=settings.ADMIN_EMAIL,
            hashed_password=hash_password(settings.ADMIN_PASSWORD),
            role=Role.ADMIN.value,
        )
        db.add(admin)
        await db.commit()
        logger.info(f"Admin account created → email: {settings.ADMIN_EMAIL}")


@asynccontextmanager
async def lifespan(app: FastAPI):
    # ── Startup ───────────────────────────────────────────────────────────────
    logger.info(f"Starting {settings.APP_NAME}")

    await create_tables()
    logger.info("PostgreSQL tables ready")

    await seed_admin()

    store = QdrantStore()
    await store.ensure_collection()
    logger.info(f"Qdrant collection '{settings.QDRANT_COLLECTION}' ready")

    yield

    # ── Shutdown ──────────────────────────────────────────────────────────────
    logger.info("Shutting down DocMind")
    from src.core.observability import langfuse as lf
    lf.flush()   # flush any buffered OTel spans before the process exits
    logger.info("Langfuse traces flushed")


app = FastAPI(
    title=settings.APP_NAME,
    description="Production RAG Application — upload docs, ask questions, get cited answers",
    version="0.1.0",
    lifespan=lifespan,
    # Hide interactive docs in production — they expose the full API surface
    docs_url="/docs" if not settings.PRODUCTION else None,
    redoc_url="/redoc" if not settings.PRODUCTION else None,
    openapi_url="/openapi.json" if not settings.PRODUCTION else None,
)

# SessionMiddleware — https_only must be True in production so the session
# cookie is never sent over plain HTTP.
app.add_middleware(
    SessionMiddleware,
    secret_key=settings.JWT_SECRET_KEY,
    https_only=settings.PRODUCTION,
)

# CORS — allow the configured frontend URL (set FRONTEND_URL env var in prod)
# and any localhost port for local development.
app.add_middleware(
    CORSMiddleware,
    allow_origins=[settings.FRONTEND_URL],      # explicit prod origin
    allow_origin_regex=r"http://localhost:\d+", # any localhost port in dev
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# Security headers — added to every response regardless of route
@app.middleware("http")
async def security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["X-XSS-Protection"] = "1; mode=block"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
    if settings.PRODUCTION:
        response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
    return response


app.include_router(api_router)


@app.get("/health", tags=["Health"])
async def health():
    return {"status": "ok", "service": settings.APP_NAME}
