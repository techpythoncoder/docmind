"""
CONCEPT — Ingestion Pipeline (Orchestrator)
─────────────────────────────────────────────────────────────────────────────
This is the main entry point for adding new documents to the system.

Full flow:
  ┌─────────┐    ┌─────────┐    ┌─────────┐    ┌─────────┐    ┌─────────┐
  │  Load   │───▶│  Chunk  │───▶│  Embed  │───▶│  Store  │───▶│  Done   │
  │Document │    │  Text   │    │Chunks   │    │Qdrant   │    │         │
  └─────────┘    └─────────┘    └─────────┘    └─────────┘    └─────────┘
     (raw text)   (512-char     (1024-dim       (vector DB
                   segments)     vectors)        indexed)

Batching during embedding:
  HuggingFace API accepts max 32 texts per request.
  We split chunks into batches of 32 before calling the API.
"""
from loguru import logger

from src.embeddings.hf_embeddings import HFEmbedder
from src.ingestion.chunker import DocumentChunker
from src.ingestion.loaders import DocumentLoader
from src.retrieval.vector_store import QdrantStore

EMBED_BATCH_SIZE = 32  # HF Inference API limit per request


class IngestionPipeline:

    def __init__(self):
        self.loader = DocumentLoader()
        self.chunker = DocumentChunker()
        self.embedder = HFEmbedder()
        self.store = QdrantStore()

    # ── Public entry points ───────────────────────────────────────────────────

    async def ingest_file(
        self,
        file_path: str,
        file_type: str,
        user_id: str = "anonymous",
        source: str | None = None,
        display_name: str | None = None,
    ) -> dict:
        """Called by POST /api/v1/ingest/file"""
        logger.info(f"Ingesting file: {file_path} (type={file_type}, user={user_id})")

        if file_type == "pdf":
            doc = self.loader.load_pdf(file_path)
        elif file_type in ("docx", "doc"):
            doc = self.loader.load_docx(file_path)
        else:
            raise ValueError(f"Unsupported file type: {file_type}")

        doc.metadata["user_id"] = user_id
        if source:
            doc.metadata["source"] = source
        # Override the temp-path filename with the real original filename
        if display_name:
            doc.metadata["filename"] = display_name
        return await self._process(doc)

    async def ingest_url(self, url: str, user_id: str = "anonymous") -> dict:
        """Called by POST /api/v1/ingest/url"""
        logger.info(f"Ingesting URL: {url} (user={user_id})")
        doc = await self.loader.load_url(url)
        doc.metadata["user_id"] = user_id
        return await self._process(doc)

    async def ingest_text(self, content: str, source: str = "raw_text", user_id: str = "anonymous") -> dict:
        """Called by POST /api/v1/ingest/text"""
        logger.info(f"Ingesting raw text: source={source} | {len(content)} chars | user={user_id}")
        doc = self.loader.load_text(content, source)
        doc.metadata["user_id"] = user_id
        return await self._process(doc)

    # ── Private orchestration ─────────────────────────────────────────────────

    async def _process(self, doc) -> dict:
        # Step 1: Chunk the document text
        chunks = self.chunker.chunk(doc.content, doc.metadata)

        if not chunks:
            raise ValueError("No content extracted from document")

        # Step 2: Embed in batches of 32
        all_embeddings = []
        for i in range(0, len(chunks), EMBED_BATCH_SIZE):
            batch = chunks[i : i + EMBED_BATCH_SIZE]
            texts = [c.text for c in batch]
            embeddings = await self.embedder.embed_batch(texts)
            all_embeddings.extend(embeddings)
            logger.debug(f"Embedded batch {i // EMBED_BATCH_SIZE + 1} | {len(texts)} chunks")

        # Step 3: Store in Qdrant
        # Each point = {text, embedding vector, metadata payload}
        payload = [
            {
                "text": chunk.text,
                "embedding": embedding,
                "metadata": chunk.metadata,
            }
            for chunk, embedding in zip(chunks, all_embeddings)
        ]
        stored_count = await self.store.upsert(payload)

        return {
            "source": doc.metadata.get("source"),
            "doc_type": doc.metadata.get("doc_type"),
            "chunks_stored": stored_count,
        }
