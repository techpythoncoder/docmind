"""
CONCEPT — Cross-Encoder Reranking
─────────────────────────────────────────────────────────────────────────────
Two types of models for relevance scoring:

1. Bi-Encoder (what embeddings use):
   - Encodes query → vector
   - Encodes document → vector
   - Score = cosine similarity between vectors
   - FAST: encode once, compare any time
   - LESS accurate: query and document encoded independently (no cross-attention)

2. Cross-Encoder (what rerankers use):
   - Takes (query, document) pair as ONE input
   - Full attention between query tokens and document tokens
   - Outputs single relevance score
   - SLOW: must process every (query, doc) pair
   - MORE accurate: sees the full relationship between query and document

The solution: use both together!
  ┌──────────────────────────────────────────────────────────────────┐
  │  Bi-Encoder (fast)                                               │
  │    Query → search 100,000 chunks → top 20 candidates            │
  │                    ↓                                             │
  │  Cross-Encoder (accurate)                                        │
  │    Score all 20 (query, chunk) pairs → keep top 5              │
  └──────────────────────────────────────────────────────────────────┘

Model: BAAI/bge-reranker-v2-m3 via HF router.
Response format: [[{"label": "LABEL_0", "score": 0.997}], ...]  — one list per pair.
"""
import httpx
from loguru import logger

from src.core.config import settings

RERANKER_URL = "https://router.huggingface.co/hf-inference/models/BAAI/bge-reranker-v2-m3"


class CrossEncoderReranker:

    def __init__(self):
        self._headers = {"Authorization": f"Bearer {settings.HF_API_TOKEN}"}

    async def rerank(
        self,
        query: str,
        documents: list[dict],
        top_k: int = 5,
    ) -> list[dict]:
        """
        FLOW:
          1. Build (query, doc) pairs for the cross-encoder
          2. POST to HF API → get relevance score per pair
          3. Sort by score descending → return top_k

        documents: list of {"text": str, "metadata": dict, ...}
        Returns reranked subset with "rerank_score" field added.
        """
        if not documents:
            return []

        pairs = [
            {"text": query, "text_pair": doc["text"]}
            for doc in documents
        ]

        try:
            async with httpx.AsyncClient(timeout=120) as client:
                response = await client.post(
                    RERANKER_URL,
                    headers=self._headers,
                    json={"inputs": pairs, "options": {"wait_for_model": True}},
                )
                response.raise_for_status()
        except (httpx.TimeoutException, httpx.HTTPStatusError) as exc:
            logger.warning(f"Reranker unavailable ({exc.__class__.__name__}), falling back to retrieval order")
            fallback = [
                {**doc, "rerank_score": doc.get("score", 0.0)}
                for doc in documents
            ]
            return fallback[:top_k]

        # Response: [[{"label": "LABEL_0", "score": float}], ...]
        raw: list = response.json()
        scores: list[float] = []
        for item in raw:
            if isinstance(item, list) and item:
                scores.append(float(item[0].get("score", 0.0)))
            elif isinstance(item, dict):
                scores.append(float(item.get("score", 0.0)))
            else:
                scores.append(float(item))

        scored_docs = [
            {**doc, "rerank_score": score}
            for doc, score in zip(documents, scores)
        ]
        scored_docs.sort(key=lambda x: x["rerank_score"], reverse=True)
        top_docs = scored_docs[:top_k]

        logger.info(
            f"Reranked {len(documents)} → top {top_k} | "
            f"best score={top_docs[0]['rerank_score']:.4f}"
        )
        return top_docs
