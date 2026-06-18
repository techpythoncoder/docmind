"""
FLOW: Every module imports `settings` from here.
Pydantic-settings reads values from .env file → validates types → raises on missing required keys.
Using @lru_cache means Settings() is only constructed once (singleton pattern).
"""
from functools import lru_cache
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # ── App ──────────────────────────────────────────────────────────────────
    APP_NAME: str = "DocMind"
    DEBUG: bool = False
    API_V1_PREFIX: str = "/api/v1"
    UPLOADS_DIR: str = "./uploads"

    # ── Groq (free LLM — Llama 3.3-70B) ─────────────────────────────────────
    GROQ_API_KEY: str
    GROQ_MODEL: str = "llama-3.3-70b-versatile"
    MAX_TOKENS: int = 4096

    # ── HuggingFace Inference API ─────────────────────────────────────────────
    # Free token at: huggingface.co/settings/tokens
    HF_API_TOKEN: str
    EMBEDDING_MODEL: str = "BAAI/bge-m3"
    EMBEDDING_DIMENSION: int = 1024         # BGE-M3 outputs 1024-dim vectors

    # ── Qdrant Vector DB ──────────────────────────────────────────────────────
    QDRANT_URL: str = "http://localhost:6333"
    QDRANT_API_KEY: str = ""           # required for Qdrant Cloud, empty for local
    QDRANT_COLLECTION: str = "docmind_docs"

    # ── PostgreSQL ────────────────────────────────────────────────────────────
    DATABASE_URL: str = "postgresql+asyncpg://docmind:docmind@localhost:5432/docmind"

    # ── Redis ─────────────────────────────────────────────────────────────────
    REDIS_URL: str = "redis://localhost:6379/0"

    # ── RAG Tuning Parameters ─────────────────────────────────────────────────
    CHUNK_SIZE: int = 512          # characters per chunk
    CHUNK_OVERLAP: int = 64        # overlap between consecutive chunks
    TOP_K_RETRIEVAL: int = 20      # how many chunks to retrieve initially
    TOP_K_RERANK: int = 5          # how many to keep after reranking

    # ── Langfuse Observability ────────────────────────────────────────────────
    # Get keys at: cloud.langfuse.com → New Project → Settings → API Keys
    LANGFUSE_PUBLIC_KEY: str = ""
    LANGFUSE_SECRET_KEY: str = ""
    LANGFUSE_HOST: str = "https://cloud.langfuse.com"  # or self-hosted URL

    # ── Backblaze B2 (file storage) ───────────────────────────────────────────
    B2_KEY_ID: str = ""
    B2_APPLICATION_KEY: str = ""
    B2_ENDPOINT: str = ""          # e.g. s3.us-east-005.backblazeb2.com
    B2_BUCKET: str = "docmind-uploads"

    # ── JWT Auth + RBAC ───────────────────────────────────────────────────────
    JWT_SECRET_KEY: str = "change-me-in-production"
    JWT_ALGORITHM: str = "HS256"
    JWT_EXPIRE_MINUTES: int = 60 * 24  # 24 hours

    # ── Default admin (seeded on startup) ─────────────────────────────────────
    ADMIN_EMAIL: str = "admin@docmind.com"
    ADMIN_PASSWORD: str = "admin@123"

    # ── OAuth (optional — leave blank to disable) ─────────────────────────────
    GOOGLE_CLIENT_ID: str = ""
    GOOGLE_CLIENT_SECRET: str = ""
    GITHUB_CLIENT_ID: str = ""
    GITHUB_CLIENT_SECRET: str = ""
    FRONTEND_URL: str = "http://localhost:3002"
    BACKEND_URL: str = "http://localhost:8000"

    # ── Production / safety guards ────────────────────────────────────────────
    # Set PRODUCTION=true in your cloud env vars — enables HTTPS-only cookies,
    # hides Swagger UI, and tightens a few other settings.
    PRODUCTION: bool = False
    MAX_FILE_SIZE_MB: int = 20          # Maximum upload size per file
    MAX_QUESTION_LENGTH: int = 2000     # Maximum query length in characters

    # ── Per-user storage quota ────────────────────────────────────────────────
    # Each Qdrant chunk ≈ 4KB vector + ~0.5KB text ≈ 4.5 KB.
    # 10,000 chunks ≈ 45 MB per user — comfortable within Qdrant Cloud's 1 GB free tier
    # even with 10–15 concurrent users.  Admins are exempt from this limit.
    MAX_CHUNKS_PER_USER: int = 10_000


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
