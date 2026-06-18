"""
CONCEPT — Chunking
─────────────────────────────────────────────────────────────────────────────
Why chunk at all?
  - LLMs have a context window limit (you can't pass a 200-page PDF as context)
  - Vector embeddings capture meaning better for short, focused passages
  - Smaller chunks = more precise retrieval

Why Recursive Character Splitter?
  It tries separators in order: paragraph → sentence → word → character
  This means it PREFERS splitting at paragraph boundaries (\n\n),
  falls back to sentences (. ) only if the chunk is still too big.
  Result: chunks respect natural language structure.

Why chunk_overlap?
  If a sentence spans two chunks, we still capture it in BOTH.
  Prevents losing context at chunk boundaries.

  Example (size=20, overlap=5):
  Text:   "The quick brown fox jumps over the lazy dog"
  Chunk1: "The quick brown fox"
  Chunk2: "fox jumps over the"   ← "fox" is repeated from chunk1
  Chunk3: "the lazy dog"
"""
from dataclasses import dataclass

from langchain_text_splitters import RecursiveCharacterTextSplitter
from loguru import logger

from src.core.config import settings


@dataclass
class Chunk:
    text: str
    metadata: dict
    chunk_index: int


class DocumentChunker:

    def __init__(self):
        self.splitter = RecursiveCharacterTextSplitter(
            chunk_size=settings.CHUNK_SIZE,
            chunk_overlap=settings.CHUNK_OVERLAP,
            # Separator priority: paragraph > newline > sentence > word > char
            separators=["\n\n", "\n", ". ", " ", ""],
            length_function=len,
        )

    def chunk(self, content: str, metadata: dict) -> list[Chunk]:
        """
        FLOW:
          1. Split full document text into raw string chunks
          2. Attach metadata + index to each chunk
          3. Filter empty chunks (can happen with noisy PDFs)

        Returns list of Chunk objects ready for embedding.
        """
        raw_chunks = self.splitter.split_text(content)

        chunks = []
        for i, text in enumerate(raw_chunks):
            if not text.strip():
                continue
            chunks.append(
                Chunk(
                    text=text.strip(),
                    metadata={
                        **metadata,              # inherit source, doc_type, filename, etc.
                        "chunk_index": i,
                        "total_chunks": len(raw_chunks),
                    },
                    chunk_index=i,
                )
            )

        logger.info(
            f"Chunked document | source={metadata.get('source', '?')} "
            f"| {len(chunks)} chunks | chunk_size={settings.CHUNK_SIZE}"
        )
        return chunks
