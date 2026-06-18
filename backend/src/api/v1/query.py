"""
Query API — JWT auth + user-scoped retrieval + Langfuse v4 tracing.

Retrieval is scoped by user_id:
  admin  → no filter (sees all users' documents)
  user   → filters Qdrant by user_id
  viewer → filters Qdrant by user_id

Trace structure in Langfuse dashboard:
  rag-query  (root span)
  ├── hybrid-retrieval  (child span)
  ├── reranking         (child span)
  └── groq-generation   (child generation — shows tokens)
"""
import json
import re

import groq as groq_sdk
from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel

from src.core.auth import CurrentUser, require_query
from src.core.config import settings
from src.core.observability import langfuse
from src.core.rate_limit import rate_limit
from src.embeddings.hf_embeddings import HFEmbedder
from src.generation.claude import generate_answer, stream_answer
from src.retrieval.hybrid import HybridRetriever
from src.retrieval.reranker import CrossEncoderReranker
from src.retrieval.vector_store import QdrantStore
from src.storage.cache import AnswerCache
from src.storage.postgres import get_chat_history, save_chat_turn

router = APIRouter()


def _rate_limit_detail(exc: groq_sdk.RateLimitError) -> str:
    """Extract 'try again in Xs' from Groq's error message for a user-friendly detail."""
    match = re.search(r"try again in ([\d.]+\s*\w+)", str(exc), re.IGNORECASE)
    suffix = f" Try again in {match.group(1)}." if match else " Please try again in a moment."
    return f"rate_limit:{suffix}"


_embedder = HFEmbedder()
_vector_store = QdrantStore()
_reranker = CrossEncoderReranker()
_answer_cache = AnswerCache()


class QueryRequest(BaseModel):
    question: str
    session_id: str
    top_k: int = 5
    stream: bool = False
    use_cache: bool = True


@router.post("/query", summary="Ask a question against your ingested documents")
async def query(
    request: QueryRequest,
    user: CurrentUser = Depends(require_query),
):
    question = request.question.strip()
    if not question:
        raise HTTPException(status_code=400, detail="Question cannot be empty")
    if len(question) > settings.MAX_QUESTION_LENGTH:
        raise HTTPException(status_code=400, detail=f"Question too long — maximum {settings.MAX_QUESTION_LENGTH} characters.")

    # Per-user query rate limit — protects Groq free-tier quota
    await rate_limit(f"rl:query:{user.user_id}", max_calls=30, window_seconds=60)

    # Admins see all documents; users/viewers see only their own
    user_filter = None if user.is_admin else {"user_id": user.user_id}

    # Cache key is scoped per user so users don't see each other's cached answers
    cache_key = f"{user.user_id}:{question}" if not user.is_admin else question

    # Manually enter the root observation so we can defer __exit__ into the
    # streaming generator — the 'with' statement would close the span at
    # 'return StreamingResponse(...)' before any tokens are generated.
    _root_ctx = langfuse.start_as_current_observation(
        name="rag-query",
        as_type="span",
        input={"question": question, "top_k": request.top_k, "user_id": user.user_id, "role": user.role},
    )
    root = _root_ctx.__enter__()

    try:
        # Step 1: Cache check (non-streaming only)
        if request.use_cache and not request.stream:
            cached = await _answer_cache.get(cache_key)
            if cached:
                root.update(output={"cached": True})
                _root_ctx.__exit__(None, None, None)
                return {**cached, "cached": True}

        # Step 2: Fast pre-check — skip embedding if user has no docs
        doc_count = await _vector_store.count(filters=user_filter)
        if doc_count == 0:
            root.update(output={"answer": "No documents found"})
            no_doc_msg = "No documents found for your account. Please upload documents first using the **Add Documents** tab."
            if request.stream:
                async def _empty():
                    yield f"data: {json.dumps(no_doc_msg)}\n\n"
                    yield f"data: [SOURCES]{json.dumps([])}\n\n"
                    yield "data: [DONE]\n\n"
                _root_ctx.__exit__(None, None, None)
                return StreamingResponse(_empty(), media_type="text/event-stream")
            _root_ctx.__exit__(None, None, None)
            return {"answer": no_doc_msg, "sources": [], "cached": False}

        # Step 3: Hybrid retrieval (scoped by user_id)
        with langfuse.start_as_current_observation(
            name="hybrid-retrieval",
            as_type="retriever",
            input={"question": question, "user_filter": user_filter},
        ) as retrieval_span:
            hybrid = HybridRetriever(vector_store=_vector_store, embedder=_embedder)
            raw_chunks = await hybrid.retrieve(question, top_k=20, filters=user_filter)
            retrieval_span.update(output={"chunks_found": len(raw_chunks)})

        if not raw_chunks:
            root.update(output={"answer": "No documents found"})
            no_doc_msg = "No relevant documents found. Please ingest documents first."
            if request.stream:
                async def empty_stream():
                    yield f"data: {json.dumps(no_doc_msg)}\n\n"
                    yield f"data: [SOURCES]{json.dumps([])}\n\n"
                    yield "data: [DONE]\n\n"
                _root_ctx.__exit__(None, None, None)
                return StreamingResponse(empty_stream(), media_type="text/event-stream")
            _root_ctx.__exit__(None, None, None)
            return {"answer": no_doc_msg, "sources": [], "cached": False}

        # Step 4: Reranking
        with langfuse.start_as_current_observation(
            name="reranking",
            as_type="span",
            input={"candidates": len(raw_chunks), "top_k": request.top_k},
        ) as rerank_span:
            reranked_chunks = await _reranker.rerank(question, raw_chunks, top_k=request.top_k)
            rerank_span.update(output={"kept": len(reranked_chunks)})

        def _build_sources(chunks: list[dict]) -> list[dict]:
            result = []
            for i, chunk in enumerate(chunks):
                meta = chunk.get("metadata", {})
                source = meta.get("source", "Unknown")
                filename = meta.get("filename") or source.rsplit("/", 1)[-1] or source
                result.append({
                    "rank": i + 1,
                    "text_preview": chunk["text"][:200] + "...",
                    "source": source,
                    "filename": filename,
                    "doc_type": meta.get("doc_type", "text"),
                    "rerank_score": round(chunk.get("rerank_score", 0), 4),
                })
            return result

        # Step 5: Load chat history
        chat_history = await get_chat_history(request.session_id, limit=20)

        # Step 6: Generate
        if request.stream:
            captured_chunks = reranked_chunks
            async def event_stream():
                full_answer: list[str] = []
                try:
                    async for token in stream_answer(question, captured_chunks, history=chat_history):
                        full_answer.append(token)
                        yield f"data: {json.dumps(token)}\n\n"
                except groq_sdk.RateLimitError as exc:
                    root.update(level="ERROR", status_message="rate_limit")
                    yield f"data: [ERROR]{_rate_limit_detail(exc)}\n\n"
                    yield "data: [DONE]\n\n"
                    return
                built_sources = _build_sources(captured_chunks)
                yield f"data: [SOURCES]{json.dumps(built_sources)}\n\n"
                yield "data: [DONE]\n\n"
                await save_chat_turn(
                    request.session_id, user.user_id, question,
                    "".join(full_answer), sources=built_sources,
                )
                root.update(output={"sources_count": len(built_sources), "streaming": True})
                _root_ctx.__exit__(None, None, None)  # close root after stream ends

            return StreamingResponse(event_stream(), media_type="text/event-stream")

        # Non-streaming path
        try:
            answer = await generate_answer(question, reranked_chunks, history=chat_history)
        except groq_sdk.RateLimitError as exc:
            root.update(level="ERROR", status_message="rate_limit")
            _root_ctx.__exit__(None, None, None)
            raise HTTPException(status_code=429, detail=_rate_limit_detail(exc))
        except Exception as e:
            root.update(level="ERROR", status_message=str(e))
            _root_ctx.__exit__(None, None, None)
            raise HTTPException(status_code=502, detail=f"LLM generation failed: {e}")

        sources = _build_sources(reranked_chunks)
        await save_chat_turn(request.session_id, user.user_id, question, answer, sources=sources)
        root.update(output={"answer": answer[:300], "sources_count": len(sources)})
        _root_ctx.__exit__(None, None, None)

    except Exception as exc:
        # Ensure root span is always closed even if something unexpected raises
        try:
            _root_ctx.__exit__(type(exc), exc, exc.__traceback__)
        except Exception:
            pass
        raise

    result = {"answer": answer, "sources": sources, "cached": False}
    if request.use_cache:
        await _answer_cache.set(cache_key, result)

    return result
