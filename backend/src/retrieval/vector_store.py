"""
CONCEPT — Vector Store (Qdrant)
─────────────────────────────────────────────────────────────────────────────
A vector store is a database optimized for storing and searching embedding vectors.
Unlike SQL (exact match) or full-text search (keyword), vector search finds
semantically similar content using Approximate Nearest Neighbor (ANN) algorithms.

Qdrant uses HNSW (Hierarchical Navigable Small World) index:
  - Think of it as a multi-layer graph where nearby vectors are connected
  - Search traverses the graph from top (few nodes) to bottom (all nodes)
  - O(log n) search time even with millions of vectors

Each stored item is a "Point":
  ┌──────────────────────────────────────────────────────┐
  │ Point                                                 │
  │   id:      "uuid-1234"     (unique identifier)       │
  │   vector:  [0.12, -0.45, ...]  (embedding, 1024 dim) │
  │   payload: {                   (metadata — filterable)│
  │     "text":     "The quick brown...",                 │
  │     "source":   "report.pdf",                        │
  │     "doc_type": "pdf",                               │
  │     "chunk_index": 3,                                │
  │   }                                                   │
  └──────────────────────────────────────────────────────┘

Metadata filtering example:
  "Search for chunks from PDF files only" →
  Filter(must=[FieldCondition(key="doc_type", match=MatchValue(value="pdf"))])
"""
import uuid

from loguru import logger
from qdrant_client import AsyncQdrantClient
from qdrant_client.models import (
    Distance,
    FieldCondition,
    Filter,
    MatchValue,
    PayloadSchemaType,
    PointStruct,
    VectorParams,
)

from src.core.config import settings


class QdrantStore:

    def __init__(self):
        self.client = AsyncQdrantClient(
            url=settings.QDRANT_URL,
            api_key=settings.QDRANT_API_KEY or None,
        )
        self.collection = settings.QDRANT_COLLECTION

    async def ensure_collection(self):
        """
        Called at startup. Creates the vector collection if it doesn't exist.
        The collection is configured for:
          - size=1024: BGE-M3 produces 1024-dimensional vectors
          - Distance.COSINE: similarity = angle between vectors (standard for embeddings)
        """
        existing = await self.client.get_collections()
        names = [c.name for c in existing.collections]

        if self.collection not in names:
            await self.client.create_collection(
                collection_name=self.collection,
                vectors_config=VectorParams(
                    size=settings.EMBEDDING_DIMENSION,
                    distance=Distance.COSINE,
                ),
            )
            logger.info(f"Created Qdrant collection: '{self.collection}'")
        else:
            logger.info(f"Qdrant collection '{self.collection}' already exists")

        # Qdrant Cloud requires payload indexes for filtered scroll/count/search.
        # create_payload_index is idempotent — safe to call on every startup.
        await self.client.create_payload_index(
            collection_name=self.collection,
            field_name="user_id",
            field_schema=PayloadSchemaType.KEYWORD,
        )
        await self.client.create_payload_index(
            collection_name=self.collection,
            field_name="source",
            field_schema=PayloadSchemaType.KEYWORD,
        )
        logger.info("Payload indexes ensured: user_id, source")

    async def upsert(self, chunks: list[dict]) -> int:
        """
        FLOW: Convert chunks → PointStruct objects → batch upsert to Qdrant

        chunks format:
          [{"text": "...", "embedding": [0.1, ...], "metadata": {...}}, ...]

        Returns number of points stored.
        """
        points = [
            PointStruct(
                id=str(uuid.uuid4()),
                vector=chunk["embedding"],
                payload={
                    "text": chunk["text"],
                    **chunk["metadata"],   # source, doc_type, chunk_index, etc.
                },
            )
            for chunk in chunks
        ]

        await self.client.upsert(collection_name=self.collection, points=points)
        logger.info(f"Stored {len(points)} vectors in Qdrant")
        return len(points)

    async def search(
        self,
        query_vector: list[float],
        top_k: int = 20,
        filters: dict | None = None,
    ) -> list[dict]:
        """
        FLOW:
          1. Take query vector (embedded question)
          2. Find top_k most similar vectors using HNSW ANN search
          3. Return their payloads (text + metadata) with cosine similarity scores

        Score range: 0.0 (dissimilar) to 1.0 (identical)
        """
        qdrant_filter = None
        if filters:
            qdrant_filter = Filter(
                must=[
                    FieldCondition(key=k, match=MatchValue(value=v))
                    for k, v in filters.items()
                ]
            )

        response = await self.client.query_points(
            collection_name=self.collection,
            query=query_vector,
            limit=top_k,
            query_filter=qdrant_filter,
            with_payload=True,
        )

        return [
            {
                "text": r.payload["text"],
                "score": r.score,
                "metadata": r.payload,
            }
            for r in response.points
        ]

    async def list_documents(self, user_filter: dict | None = None) -> list[dict]:
        """Return unique documents with metadata. Admin passes None to see all users' docs."""
        qdrant_filter = None
        if user_filter:
            qdrant_filter = Filter(
                must=[FieldCondition(key=k, match=MatchValue(value=v)) for k, v in user_filter.items()]
            )

        all_points = []
        offset = None
        while True:
            batch, next_offset = await self.client.scroll(
                collection_name=self.collection,
                scroll_filter=qdrant_filter,
                with_payload=["source", "doc_type", "user_id"],
                limit=1000,
                offset=offset,
            )
            all_points.extend(batch)
            if next_offset is None:
                break
            offset = next_offset

        docs: dict[str, dict] = {}
        for r in all_points:
            p = r.payload or {}
            source = p.get("source", "unknown")
            if source not in docs:
                docs[source] = {
                    "source": source,
                    "doc_type": p.get("doc_type", "unknown"),
                    "user_id": p.get("user_id", "unknown"),
                    "chunk_count": 0,
                }
            docs[source]["chunk_count"] += 1

        return sorted(docs.values(), key=lambda d: d["source"])

    async def delete_document(self, source: str, user_filter: dict | None = None) -> None:
        """Delete all chunks for a source, optionally scoped to a user."""
        must = [FieldCondition(key="source", match=MatchValue(value=source))]
        if user_filter:
            must += [FieldCondition(key=k, match=MatchValue(value=v)) for k, v in user_filter.items()]
        await self.client.delete(
            collection_name=self.collection,
            points_selector=Filter(must=must),
        )
        logger.info(f"Deleted document source='{source}' filter={user_filter}")

    async def get_chunks_by_source(self, source: str, user_filter: dict | None = None) -> list[dict]:
        """Return all text chunks for a document, ordered by chunk_index."""
        must = [FieldCondition(key="source", match=MatchValue(value=source))]
        if user_filter:
            must += [FieldCondition(key=k, match=MatchValue(value=v)) for k, v in user_filter.items()]

        results, _ = await self.client.scroll(
            collection_name=self.collection,
            scroll_filter=Filter(must=must),
            with_payload=["text", "chunk_index", "doc_type"],
            with_vectors=False,
            limit=500,
        )
        chunks = [
            {"index": r.payload.get("chunk_index", i), "text": r.payload.get("text", "")}
            for i, r in enumerate(results)
        ]
        return sorted(chunks, key=lambda c: c["index"])

    async def count(self, filters: dict | None = None) -> int:
        """Fast document count — used to short-circuit queries when no docs exist."""
        qdrant_filter = None
        if filters:
            qdrant_filter = Filter(
                must=[
                    FieldCondition(key=k, match=MatchValue(value=v))
                    for k, v in filters.items()
                ]
            )
        result = await self.client.count(
            collection_name=self.collection,
            count_filter=qdrant_filter,
            exact=True,
        )
        return result.count

    async def delete_by_source(self, source: str):
        """Remove all chunks belonging to a specific document (by source path/URL)."""
        await self.client.delete(
            collection_name=self.collection,
            points_selector=Filter(
                must=[FieldCondition(key="source", match=MatchValue(value=source))]
            ),
        )
        logger.info(f"Deleted all chunks for source: {source}")

    async def list_sources(self) -> list[str]:
        """Get unique document sources stored in the collection."""
        results, _ = await self.client.scroll(
            collection_name=self.collection,
            with_payload=["source"],
            limit=10000,
        )
        sources = list({r.payload.get("source") for r in results if r.payload})
        return sorted(sources)
