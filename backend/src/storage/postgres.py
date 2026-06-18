"""
CONCEPT — PostgreSQL with SQLAlchemy Async
─────────────────────────────────────────────────────────────────────────────
Why PostgreSQL alongside Qdrant?
  Qdrant stores: vectors + chunk payloads (for semantic search)
  PostgreSQL stores: structured relational data that SQL handles best:
    - Chat sessions: one session = one conversation thread per user
    - Chat messages: the individual turns within a session
    - User accounts: login, roles, auth

SQLAlchemy async stack:
  create_async_engine  → manages connection pool to PostgreSQL
  async_sessionmaker   → factory that creates AsyncSession objects
  AsyncSession         → unit of work (one request = one session)
"""
import json
import uuid
from datetime import UTC, datetime

from loguru import logger
from sqlalchemy import Boolean, Column, DateTime, Integer, String, Text, func, select, desc, delete, text
from sqlalchemy.ext.asyncio import AsyncAttrs, AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase

from src.core.config import settings

# ── Engine & Session Factory ──────────────────────────────────────────────────

engine = create_async_engine(
    settings.DATABASE_URL,
    echo=settings.DEBUG,
    pool_size=10,
    max_overflow=20,
    pool_pre_ping=True,
    pool_recycle=300,
)

async_session_maker = async_sessionmaker(
    engine,
    class_=AsyncSession,
    expire_on_commit=False,
)


# ── ORM Models ────────────────────────────────────────────────────────────────

class Base(AsyncAttrs, DeclarativeBase):
    pass


class Document(Base):
    """Registry of ingested documents."""
    __tablename__ = "documents"

    id = Column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    filename = Column(String, nullable=False)
    source = Column(String, nullable=False, unique=True)
    doc_type = Column(String, nullable=False)
    chunk_count = Column(Integer, default=0)
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(UTC))


class User(Base):
    """User accounts with role-based access control."""
    __tablename__ = "users"

    id = Column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    username = Column(String(50), unique=True, nullable=False, index=True)
    email = Column(String(255), unique=True, nullable=True)
    hashed_password = Column(String, nullable=False)
    role = Column(String(20), nullable=False, default="user")  # admin | user | viewer
    is_active = Column(Boolean, default=True)
    first_name = Column(String(80), nullable=True)
    last_name = Column(String(80), nullable=True)
    avatar_b2_key = Column(String, nullable=True)  # B2 object key for profile picture
    totp_secret = Column(String, nullable=True)
    two_fa_enabled = Column(Boolean, default=False, nullable=False)
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(UTC))


class ChatSession(Base):
    """One conversation thread per user."""
    __tablename__ = "chat_sessions"

    id = Column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    user_id = Column(String, nullable=False, index=True)
    title = Column(String(120), nullable=False, default="New Chat")  # first user message (truncated)
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(UTC))
    updated_at = Column(DateTime(timezone=True), default=lambda: datetime.now(UTC))


class ChatMessage(Base):
    """Individual turns within a chat session."""
    __tablename__ = "chat_messages"

    id = Column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    session_id = Column(String, nullable=False, index=True)
    role = Column(String, nullable=False)       # "user" | "assistant"
    content = Column(Text, nullable=False)
    sources_json = Column(Text, nullable=True)  # JSON array of source objects (assistant only)
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(UTC))


# ── Setup ─────────────────────────────────────────────────────────────────────

async def create_tables():
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
        # Safe migrations for columns added after initial schema
        for stmt in [
            "ALTER TABLE chat_messages ADD COLUMN IF NOT EXISTS sources_json TEXT;",
            "ALTER TABLE users ADD COLUMN IF NOT EXISTS first_name VARCHAR(80);",
            "ALTER TABLE users ADD COLUMN IF NOT EXISTS last_name VARCHAR(80);",
            "ALTER TABLE users ADD COLUMN IF NOT EXISTS avatar_b2_key TEXT;",
            "ALTER TABLE users ADD COLUMN IF NOT EXISTS totp_secret TEXT;",
            "ALTER TABLE users ADD COLUMN IF NOT EXISTS two_fa_enabled BOOLEAN NOT NULL DEFAULT FALSE;",
        ]:
            await conn.execute(text(stmt))
    logger.info("PostgreSQL tables created/verified")


async def get_db():
    async with async_session_maker() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise


# ── Chat helpers ──────────────────────────────────────────────────────────────

async def get_sessions(user_id: str) -> list[dict]:
    """Return all sessions for a user, most recently updated first."""
    async with async_session_maker() as db:
        result = await db.execute(
            select(ChatSession)
            .where(ChatSession.user_id == user_id)
            .order_by(desc(ChatSession.updated_at))
        )
        rows = result.scalars().all()
    return [
        {"id": r.id, "title": r.title, "created_at": r.created_at.isoformat()}
        for r in rows
    ]


async def session_belongs_to_user(session_id: str, user_id: str) -> bool:
    """Return True if the session exists and belongs to user_id."""
    async with async_session_maker() as db:
        result = await db.execute(
            select(ChatSession)
            .where(ChatSession.id == session_id, ChatSession.user_id == user_id)
        )
        return result.scalar_one_or_none() is not None


async def get_chat_history(session_id: str, limit: int = 20, offset: int = 0) -> list[dict]:
    """Return `limit` messages for a session starting at `offset` from newest, oldest first."""
    async with async_session_maker() as db:
        result = await db.execute(
            select(ChatMessage)
            .where(ChatMessage.session_id == session_id)
            .order_by(desc(ChatMessage.created_at))
            .offset(offset)
            .limit(limit)
        )
        rows = result.scalars().all()
    return [
        {
            "role": r.role,
            "content": r.content,
            "sources": json.loads(r.sources_json) if r.sources_json else None,
        }
        for r in reversed(rows)
    ]


async def count_chat_messages(session_id: str) -> int:
    """Return total number of messages in a session."""
    async with async_session_maker() as db:
        result = await db.execute(
            select(func.count(ChatMessage.id)).where(ChatMessage.session_id == session_id)
        )
        return result.scalar_one()


async def save_chat_turn(
    session_id: str,
    user_id: str,
    question: str,
    answer: str,
    sources: list | None = None,
) -> None:
    """Persist one Q&A turn and create/update the session record."""
    async with async_session_maker() as db:
        result = await db.execute(select(ChatSession).where(ChatSession.id == session_id))
        session_row = result.scalar_one_or_none()

        if session_row is None:
            title = question[:80] + ("…" if len(question) > 80 else "")
            db.add(ChatSession(id=session_id, user_id=user_id, title=title))
        else:
            session_row.updated_at = datetime.now(UTC)

        db.add(ChatMessage(session_id=session_id, role="user", content=question))
        db.add(ChatMessage(
            session_id=session_id,
            role="assistant",
            content=answer,
            sources_json=json.dumps(sources) if sources else None,
        ))
        await db.commit()


async def delete_session(session_id: str, user_id: str) -> bool:
    """Delete a session and all its messages. Returns False if not found/owned."""
    async with async_session_maker() as db:
        result = await db.execute(
            select(ChatSession)
            .where(ChatSession.id == session_id, ChatSession.user_id == user_id)
        )
        row = result.scalar_one_or_none()
        if row is None:
            return False
        await db.execute(delete(ChatMessage).where(ChatMessage.session_id == session_id))
        await db.delete(row)
        await db.commit()
    return True
