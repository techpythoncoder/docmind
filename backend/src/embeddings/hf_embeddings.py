"""
CONCEPT — Text Embeddings
─────────────────────────────────────────────────────────────────────────────
An embedding converts text into a list of numbers (a vector).

Example:
  "climate change causes floods" → [0.12, -0.45, 0.78, ... ]  (1024 numbers)
  "global warming leads to floods" → [0.11, -0.44, 0.80, ... ] (very similar!)
  "stock market crashed today"    → [0.91, 0.23, -0.67, ... ] (very different)

The key insight: semantically similar sentences produce numerically similar vectors.
We measure similarity using cosine similarity (angle between vectors).

Why BGE-M3?
  - Free, state-of-the-art (outperforms OpenAI on many benchmarks)
  - 1024 dimensions
  - Multilingual (100+ languages)
  - Handles long documents up to 8192 tokens

FLOW:
  text → HuggingFace InferenceClient (hf-inference provider) → list of 1024 floats

We include EmbeddingCache to avoid re-embedding the same chunk twice.
Cache key = SHA256 hash of the text (unique fingerprint).
"""
import hashlib
import json
from typing import Optional

from huggingface_hub import AsyncInferenceClient
from loguru import logger

from src.core.config import settings


class HFEmbedder:

    def __init__(self):
        self._client = AsyncInferenceClient(
            provider="hf-inference",
            token=settings.HF_API_TOKEN,
        )

    async def embed_one(self, text: str) -> list[float]:
        """Embed a single string (used for query embedding at query time)."""
        results = await self.embed_batch([text])
        return results[0]

    async def embed_batch(self, texts: list[str]) -> list[list[float]]:
        """
        FLOW:
          1. POST the full list of texts to HF Inference API in one call
          2. Receive 2D array (num_texts, 1024); convert rows to Python lists

        InferenceClient handles URL routing and auth automatically.
        Passing a list returns shape (N, 1024) — one vector per text.
        """
        result = await self._client.feature_extraction(texts, model=settings.EMBEDDING_MODEL)
        # result is numpy ndarray shape (N, dim) or (dim,) for single text
        import numpy as np
        arr = np.array(result)
        if arr.ndim == 1:
            arr = arr[np.newaxis, :]  # single text → (1, dim)
        embeddings = arr.tolist()
        logger.debug(f"Embedded {len(texts)} texts | dim={arr.shape[-1]}")
        return embeddings


class EmbeddingCache:
    """
    Redis-backed cache to avoid re-embedding identical text.
    Saves HF API calls during re-ingestion of the same documents.

    FLOW:
      embed_one(text) → hash text → check Redis → HIT: return cached vector
                                                 → MISS: call HF API → cache → return
    """

    TTL_SECONDS = 60 * 60 * 24 * 7  # 7 days

    def __init__(self, redis_client):
        self.redis = redis_client
        self.embedder = HFEmbedder()

    def _key(self, text: str) -> str:
        return f"emb:{hashlib.sha256(text.encode()).hexdigest()}"

    async def embed_one(self, text: str) -> list[float]:
        key = self._key(text)
        cached = await self.redis.get(key)
        if cached:
            return json.loads(cached)

        vector = await self.embedder.embed_one(text)
        await self.redis.setex(key, self.TTL_SECONDS, json.dumps(vector))
        return vector

    async def embed_batch(self, texts: list[str]) -> list[list[float]]:
        results: list[Optional[list[float]]] = []
        uncached_indices: list[int] = []
        uncached_texts: list[str] = []

        # Check cache for each text
        for i, text in enumerate(texts):
            cached = await self.redis.get(self._key(text))
            if cached:
                results.append(json.loads(cached))
            else:
                results.append(None)
                uncached_indices.append(i)
                uncached_texts.append(text)

        # Fetch only uncached texts from HF API
        if uncached_texts:
            new_embeddings = await self.embedder.embed_batch(uncached_texts)
            for idx, embedding in zip(uncached_indices, new_embeddings):
                results[idx] = embedding
                await self.redis.setex(
                    self._key(texts[idx]), self.TTL_SECONDS, json.dumps(embedding)
                )

        logger.debug(
            f"Embed batch: {len(texts)} total | "
            f"{len(texts) - len(uncached_texts)} from cache | "
            f"{len(uncached_texts)} from HF API"
        )
        return results  # type: ignore
