"""
CONCEPT — Hybrid Search with RRF (Reciprocal Rank Fusion)
─────────────────────────────────────────────────────────────────────────────
Hybrid search = Dense retrieval (semantic) + Sparse retrieval (keyword)

The problem: how do you merge two ranked lists into one?
  Dense results:   [A, C, B, D, E]   (ranked by cosine similarity)
  Sparse results:  [B, A, E, F, G]   (ranked by BM25 score)

  We can't just average raw scores — they're on completely different scales.

Solution: Reciprocal Rank Fusion (RRF)
  Instead of using raw scores, use the RANK POSITION.
  RRF score for a document = Σ 1 / (k + rank)
  where k=60 is a constant that reduces the impact of very high ranks.

  Example (k=60):
    Document A: rank 1 in dense, rank 2 in sparse
      RRF(A) = 1/(60+1) + 1/(60+2) = 0.01639 + 0.01613 = 0.03252

    Document B: rank 3 in dense, rank 1 in sparse
      RRF(B) = 1/(60+3) + 1/(60+1) = 0.01587 + 0.01639 = 0.03226

    Document C: rank 2 in dense only
      RRF(C) = 1/(60+2) = 0.01613

  Result: A > B > C  — documents in BOTH lists get boosted naturally.

Full hybrid retrieval flow:
  Question
    ├─▶ [Dense] Embed question → Qdrant search → top 20 chunks
    └─▶ [Sparse] Tokenize question → BM25 score → top 20 chunks
          ↓
        RRF Fusion → merged, deduplicated ranking
          ↓
        Top N results passed to reranker
"""
from loguru import logger

from src.embeddings.hf_embeddings import HFEmbedder
from src.retrieval.bm25 import BM25Result, BM25Retriever
from src.retrieval.vector_store import QdrantStore


def reciprocal_rank_fusion(
    dense_results: list[dict],
    sparse_results: list[BM25Result],
    k: int = 60,
) -> list[dict]:
    """
    Merge dense + sparse ranked lists using RRF formula.
    Returns unified list sorted by combined RRF score.
    """
    rrf_scores: dict[str, float] = {}
    doc_map: dict[str, dict] = {}

    # Dense results contribution
    for rank, result in enumerate(dense_results, start=1):
        key = result["text"][:150]  # use text prefix as dedup key
        rrf_scores[key] = rrf_scores.get(key, 0.0) + 1.0 / (k + rank)
        doc_map[key] = result

    # Sparse results contribution
    for rank, result in enumerate(sparse_results, start=1):
        key = result.text[:150]
        rrf_scores[key] = rrf_scores.get(key, 0.0) + 1.0 / (k + rank)
        if key not in doc_map:
            doc_map[key] = {
                "text": result.text,
                "metadata": result.metadata,
                "score": result.score,
            }

    # Sort by fused score
    ranked = sorted(rrf_scores.items(), key=lambda x: x[1], reverse=True)

    return [
        {**doc_map[key], "rrf_score": round(score, 6)}
        for key, score in ranked
    ]


class HybridRetriever:

    def __init__(self, vector_store: QdrantStore, embedder: HFEmbedder):
        self.vector_store = vector_store
        self.embedder = embedder

    async def retrieve(
        self,
        query: str,
        top_k: int = 20,
        filters: dict | None = None,
    ) -> list[dict]:
        """
        FLOW:
          1. Dense: embed query → Qdrant ANN search → top_k chunks
          2. Sparse: BM25 over the dense results (cheaper than full corpus scan)
          3. RRF fusion → reranked merged list

        Note: BM25 runs over dense results, not the full corpus.
        For a full hybrid approach at scale, use Qdrant's native sparse vector support.
        """
        # Step 1: Dense retrieval (semantic)
        query_vector = await self.embedder.embed_one(query)
        dense_results = await self.vector_store.search(
            query_vector=query_vector,
            top_k=top_k,
            filters=filters,
        )
        logger.debug(f"Dense retrieval: {len(dense_results)} chunks")

        if not dense_results:
            return []

        # Step 2: Sparse retrieval (keyword) over the dense result set
        corpus = [{"text": r["text"], "metadata": r["metadata"]} for r in dense_results]
        bm25 = BM25Retriever(corpus)
        sparse_results = bm25.search(query, top_k=top_k)
        logger.debug(f"Sparse retrieval: {len(sparse_results)} chunks with score > 0")

        # Step 3: RRF fusion
        fused = reciprocal_rank_fusion(dense_results, sparse_results)
        logger.info(f"Hybrid retrieval complete: {len(fused)} unique chunks")

        return fused
