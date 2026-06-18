"""
CONCEPT — Redis Cache
─────────────────────────────────────────────────────────────────────────────
Redis is an in-memory key-value store — think of it as a super-fast dictionary
that persists across requests.

In DocMind, Redis serves three purposes:

1. Embedding Cache (EmbeddingCache class)
   - Ingesting the same document twice shouldn't re-call the HF API
   - Key = SHA256(chunk_text) → Value = JSON-encoded embedding vector
   - TTL = 7 days (auto-expires stale entries)

2. Answer Cache (AnswerCache class)
   - Same exact question asked twice → return cached answer immediately
   - Key = SHA256(question) → Value = JSON-encoded answer + sources
   - TTL = 1 hour (answers may change as new docs are ingested)

3. Rate Limiting (future)
   - INCR + EXPIRE per API key to enforce request limits

FLOW (answer cache):
  POST /api/v1/query { question: "What is X?" }
    → hash question
    → Redis GET → HIT: return cached answer (< 1ms)
                → MISS: run full RAG pipeline → Redis SET → return answer

Connection: redis.asyncio connects once, reuses connection across requests.
_client is a module-level singleton to avoid creating a new connection per request.
"""
import hashlib
import json
from typing import Optional

import redis.asyncio as redis
from loguru import logger

from src.core.config import settings

_client: Optional[redis.Redis] = None


def get_redis() -> redis.Redis:
    """Returns shared Redis client (singleton)."""
    global _client
    if _client is None:
        _client = redis.from_url(settings.REDIS_URL, decode_responses=True)
    return _client


def _sha256(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


# ── Embedding Cache ───────────────────────────────────────────────────────────

class EmbeddingCache:
    TTL = 60 * 60 * 24 * 7  # 7 days

    def __init__(self):
        self.redis = get_redis()

    def _key(self, text: str) -> str:
        return f"emb:{_sha256(text)}"

    async def get(self, text: str) -> Optional[list[float]]:
        raw = await self.redis.get(self._key(text))
        return json.loads(raw) if raw else None

    async def set(self, text: str, embedding: list[float]):
        await self.redis.setex(self._key(text), self.TTL, json.dumps(embedding))


# ── Answer Cache ──────────────────────────────────────────────────────────────

class AnswerCache:
    TTL = 60 * 60  # 1 hour

    def __init__(self):
        self.redis = get_redis()

    def _key(self, question: str) -> str:
        return f"ans:{_sha256(question.lower().strip())}"

    async def get(self, question: str) -> Optional[dict]:
        raw = await self.redis.get(self._key(question))
        if raw:
            logger.debug(f"Answer cache HIT for: '{question[:60]}'")
            return json.loads(raw)
        return None

    async def set(self, question: str, result: dict):
        await self.redis.setex(self._key(question), self.TTL, json.dumps(result))
        logger.debug(f"Answer cached for: '{question[:60]}'")
