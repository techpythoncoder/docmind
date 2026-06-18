# DocMind — RAG Document Intelligence

DocMind is a production-ready Retrieval-Augmented Generation (RAG) system designed to let users securely upload documents (PDF, DOCX, Text, or URLs), parse and index them, and ask natural language questions with source citations.

---

## Architecture Diagram

The diagram below represents the complete end-to-end data flow for both the **Ingestion Pipeline** and the **Query Retrieval Loop**.

```mermaid
graph TD
    %% User Actions
    User[User / Client] -- 1. Uploads File / Paste URL --> IngestRoute[POST /api/v1/ingest]
    User -- 1. Asks Question --> QueryRoute[POST /api/v1/query]

    subgraph Backend [FastAPI Service]
        %% Ingestion Flow
        IngestRoute --> RateLimiter[Rate Limiter & Quota Check]
        RateLimiter --> B2Upload[Upload to Backblaze B2]
        B2Upload --> DocLoader[Document Loader]
        DocLoader --> Chunker[Recursive Chunker]
        Chunker --> HFEmbed[HuggingFace Embedder]
        HFEmbed --> QdrantUpsert[Qdrant Upsert]

        %% Query Flow
        QueryRoute --> QueryLimit[Rate Limiter]
        QueryLimit --> CacheCheck{Cache Hit?}
        CacheCheck -- Yes --> ReturnCache[Return Cached Answer]
        CacheCheck -- No --> QdrantCount{User Has Docs?}
        QdrantCount -- No --> ReturnNoDocs[Prompt Upload Docs]
        QdrantCount -- Yes --> DenseSearch[Qdrant Dense Search]
        DenseSearch --> BM25Search[BM25 Sparse Search]
        BM25Search --> RRF[Reciprocal Rank Fusion]
        RRF --> Reranker[BGE Cross-Encoder Reranker]
        Reranker --> HistoryFetch[Fetch Postgres Chat History]
        HistoryFetch --> LLMStream[Groq Stream Answer]
        LLMStream --> SaveTurn[Save Conversation Turn]
    end

    %% External Infrastructure
    B2Upload --> B2[(Backblaze B2)]
    QdrantUpsert --> Qdrant[(Qdrant Cloud)]
    DenseSearch --> Qdrant
    HFEmbed --> HF[HuggingFace Inference API]
    Reranker --> HF
    LLMStream --> Groq[Groq Llama 3.3 API]
    SaveTurn --> Postgres[(PostgreSQL DB)]
    HistoryFetch --> Postgres
    CacheCheck --> Redis[(Redis Cache)]
    SaveTurn --> Redis
    ReturnCache --> User
    LLMStream -- SSE Tokens --> User
```

---

## Technical Stack & Infrastructure

DocMind is structured as a decoupled monorepo:
1. **Frontend**: Next.js (App Router) + TypeScript + TailwindCSS + Shadcn UI components.
2. **Backend**: FastAPI (Python) + SQLModel/SQLAlchemy (Asyncpg) + Uvicorn.
3. **Database Layer**:
   - **PostgreSQL**: Stores relational structures (users, roles, sessions, chat history).
   - **Qdrant**: Stores vector embeddings and chunk payloads (for semantic search).
   - **Redis**: Serves as the caching layer (answers and embeddings) and manages rate limit states.
   - **Backblaze B2**: S3-compatible object storage for uploading raw files and avatar images.
4. **AI & Inference**:
   - **Groq API**: Serves the Llama 3.3-70B model for fast, high-quality generation.
   - **HuggingFace Inference Client**: Powering the dense embeddings (`BAAI/bge-m3`) and cross-encoder reranking (`BAAI/bge-reranker-v2-m3`).

---

## Core Components Breakdown

### 1. The Ingestion Pipeline (`/backend/src/ingestion/`)

* **Document Loaders (`loaders.py`)**: Supports PDF extraction using `PdfReader` (which inserts `[Page N]` tags to facilitate page-based citation tracking), DOCX parsing using `docx`, URL scraping using `BeautifulSoup` (cleaning scripts, CSS, header, and footer tags), and raw text parsing.
* **Text Chunker (`chunker.py`)**: Uses LangChain's `RecursiveCharacterTextSplitter` configured with a chunk size of `512` and overlap of `64`. Splitting is prioritized sequentially: paragraphs (`\n\n`), single newlines (`\n`), sentences (`. `), words (` `), and characters (`""`).
* **Embeddings (`hf_embeddings.py`)**: Converts chunks into `1024`-dimension vectors using BGE-M3. Ingestion chunks are processed in batches of 32 to respect HuggingFace Inference API payload constraints.
* **Vector Store (`vector_store.py`)**: Manages collection setup in Qdrant (using `Distance.COSINE` similarity metric) and handles point indexing. Points are upserted with metadata payloads carrying the `user_id`, `source`, `doc_type`, and `chunk_index`.

### 2. The Retrieval & Query Flow (`/backend/src/api/v1/query.py`)

* **Cache Lookup**: Before performing dense/sparse search, standard (non-streaming) queries hit the Redis-backed `AnswerCache`. The cache key is user-scoped (e.g., `user_id:question`) to ensure privacy.
* **Fast Pre-check**: Checks if the user has any documents in Qdrant. If the count is 0, the backend immediately returns an empty state, skipping costly embedding generation.
* **Hybrid Search (`hybrid.py`)**: 
  - **Dense Search**: Searches Qdrant for the top 20 candidate vectors.
  - **Sparse Search**: Generates BM25 keyword rankings over the retrieved dense candidate list.
  - **RRF (Reciprocal Rank Fusion)**: Combines dense and sparse lists based on their rank placement (weighted using $k=60$) to build a unified ranking.
* **Reranker (`reranker.py`)**: Sends the RRF merged candidates to HuggingFace for Cross-Encoder scoring (`BAAI/bge-reranker-v2-m3`), selecting the top 5 most relevant chunks to use as prompt context.
* **Generation & Stream (`claude.py`)**: Generates answers using Groq (`llama-3.3-70b-versatile`). It supports full server-sent event (SSE) token streaming. Sources are appended to the stream once generation ends.
* **History Persistence**: Conversation turns are persisted asynchronously to PostgreSQL in the `chat_messages` table under a session UUID.

### 3. Security, RBAC & 2FA (`/backend/src/core/`)

* **Role-Based Access Control (RBAC)**: Defines three roles:
  * `admin`: Complete administrative oversight. Can view/delete all users' documents.
  * `user`: Can upload documents and ask questions. Storage is capped via quota (e.g., `MAX_CHUNKS_PER_USER`).
  * `viewer`: Read-only/Query-only. Cannot ingest or delete documents.
* **OAuth Integration**: Support for OAuth authentication flow with Google and GitHub.
* **Two-Factor Authentication (2FA)**: Leverages TOTP verification secrets stored in Postgres. Users can activate 2FA through the profile settings tab in the UI.

---

## Architectural & Codebase Observations

* **BM25 Scope Restriction**: The `BM25Retriever` evaluates relevance only over the dense result set retrieved from Qdrant, rather than scanning the entire corpus. If the dense vector lookup fails to capture a document, the sparse BM25 step will not find it.
* **Duplicate `EmbeddingCache` Classes**: There are two separate implementations of `EmbeddingCache` (`hf_embeddings.py` and `cache.py`). Neither class is currently integrated into the `IngestionPipeline` in `pipeline.py`.
* **Observation-Based Span Exiting**: In `/backend/src/api/v1/query.py`, the RAG query trace relies on manually invoking the `__enter__` and `__exit__` context methods of Langfuse to ensure traces are not prematurely closed during asynchronous streaming.
