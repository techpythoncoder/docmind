"""
CONCEPT — BM25 Sparse Retrieval
─────────────────────────────────────────────────────────────────────────────
BM25 (Best Match 25) is a keyword-based ranking algorithm.
It's the backbone of traditional search engines (Elasticsearch uses it by default).

How it works:
  - Counts term frequency (TF): how often does "python" appear in this chunk?
  - Adjusts for document length: long docs get penalized (they naturally have more terms)
  - Weighs inverse document frequency (IDF): rare terms are more important
    ("the" appears everywhere → low weight; "photosynthesis" is rare → high weight)

Formula (simplified):
  score(chunk, query) = Σ IDF(term) × TF(term, chunk) × (k1 + 1)
                              ──────────────────────────────
                              TF(term, chunk) + k1 × (1 - b + b × len/avglen)

Why use BM25 alongside dense embeddings?
  - Dense embeddings: great at SEMANTIC similarity ("car" ≈ "automobile")
  - BM25: great at EXACT matches ("PostgreSQL version 16" → finds "PostgreSQL version 16")
  - Together (hybrid search): best of both worlds

Limitation: BM25 is in-memory here.
For production at scale, use Qdrant's built-in sparse vectors or Elasticsearch.
"""
from dataclasses import dataclass

from rank_bm25 import BM25Okapi


@dataclass
class BM25Result:
    text: str
    score: float
    metadata: dict


class BM25Retriever:

    def __init__(self, corpus: list[dict]):
        """
        corpus: list of {"text": str, "metadata": dict}
        These are typically ALL chunks retrieved from Qdrant first,
        then BM25 re-ranks them by keyword relevance.

        Tokenization: simple whitespace split (lowercase).
        Production upgrade: use NLTK or spaCy for better tokenization.
        """
        self.corpus = corpus
        tokenized_corpus = [doc["text"].lower().split() for doc in corpus]
        self.bm25 = BM25Okapi(tokenized_corpus)

    def search(self, query: str, top_k: int = 20) -> list[BM25Result]:
        """
        FLOW:
          1. Tokenize query ("What is climate change?" → ["what", "is", "climate", "change"])
          2. Score every document in corpus against tokenized query
          3. Sort by score → return top_k

        Chunks with score=0 are excluded (no query terms found).
        """
        tokenized_query = query.lower().split()
        scores = self.bm25.get_scores(tokenized_query)

        # Pair score with corpus item, sort descending
        indexed = sorted(enumerate(scores), key=lambda x: x[1], reverse=True)

        results = []
        for idx, score in indexed[:top_k]:
            if score == 0:
                break  # remaining all have score 0, skip
            results.append(
                BM25Result(
                    text=self.corpus[idx]["text"],
                    score=float(score),
                    metadata=self.corpus[idx].get("metadata", {}),
                )
            )

        return results
