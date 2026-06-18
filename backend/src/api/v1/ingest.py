"""
Ingestion API — JWT auth + user-scoped documents + Langfuse v4 tracing.

Each ingested chunk is tagged with the caller's user_id in Qdrant payload.
Users only ever retrieve their own chunks at query time.
Admins can ingest on behalf of any user.
"""
import os
import tempfile

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from loguru import logger
from pydantic import BaseModel, HttpUrl

from src.core.auth import CurrentUser, require_ingest
from src.core.config import settings
from src.core.observability import langfuse
from src.core.rate_limit import rate_limit
from src.ingestion.pipeline import IngestionPipeline
from src.retrieval.vector_store import QdrantStore
from src.storage.b2 import upload_file as b2_upload

_vector_store = QdrantStore()


async def _check_quota(user_id: str) -> None:
    """Raise 413 if the user has reached their chunk storage limit. Admins are exempt."""
    used = await _vector_store.count(filters={"user_id": user_id})
    if used >= settings.MAX_CHUNKS_PER_USER:
        raise HTTPException(
            status_code=413,
            detail=(
                f"Storage limit reached ({used:,} / {settings.MAX_CHUNKS_PER_USER:,} chunks). "
                "Delete some documents to free up space before uploading more."
            ),
        )

MIME_TYPES = {"pdf": "application/pdf", "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document", "doc": "application/msword"}

router = APIRouter()

SUPPORTED_TYPES = {"pdf", "docx", "doc"}


class URLIngestRequest(BaseModel):
    url: HttpUrl


class TextIngestRequest(BaseModel):
    content: str
    source: str = "raw_text"


@router.post("/ingest/file", summary="Upload PDF or DOCX for ingestion")
async def ingest_file(
    file: UploadFile = File(...),
    user: CurrentUser = Depends(require_ingest),
):
    # 5 ingestions per user per hour — protects HF embedding API quota
    await rate_limit(f"rl:ingest:{user.user_id}", max_calls=5, window_seconds=3600)
    if not user.is_admin:
        await _check_quota(user.user_id)

    if not file.filename:
        raise HTTPException(status_code=400, detail="Filename is required")

    ext = file.filename.rsplit(".", 1)[-1].lower()
    if ext not in SUPPORTED_TYPES:
        raise HTTPException(
            status_code=400,
            detail=f"Unsupported file type '{ext}'. Supported: {SUPPORTED_TYPES}",
        )

    content = await file.read()
    max_bytes = settings.MAX_FILE_SIZE_MB * 1024 * 1024
    if len(content) > max_bytes:
        raise HTTPException(
            status_code=413,
            detail=f"File too large — maximum size is {settings.MAX_FILE_SIZE_MB} MB.",
        )

    with langfuse.start_as_current_observation(
        name="ingest-file",
        as_type="span",
        input={"filename": file.filename, "doc_type": ext, "user_id": user.user_id},
    ) as span:
        try:
            # 1. Upload original file to B2 for later preview/download
            mime = MIME_TYPES.get(ext, "application/octet-stream")
            b2_key = await b2_upload(user.user_id, file.filename, content, mime)
            logger.info(f"Uploaded to B2: {b2_key} ({len(content)} bytes)")

            # 2. Write to temp file so the pipeline can parse it
            with tempfile.NamedTemporaryFile(suffix=f".{ext}", delete=False) as tmp:
                tmp.write(content)
                tmp_path = tmp.name

            try:
                pipeline = IngestionPipeline()
                # Pass b2_key as source so Qdrant stores the B2 path, not the temp path
                result = await pipeline.ingest_file(
                    tmp_path, ext,
                    user_id=user.user_id,
                    source=b2_key,
                    display_name=file.filename,
                )
            finally:
                os.unlink(tmp_path)

            span.update(output={"chunks_stored": result["chunks_stored"]})

        except ValueError as e:
            span.update(level="ERROR", status_message=str(e))
            raise HTTPException(status_code=422, detail=str(e))

    return {"status": "ingested", **result}


def _url_error_message(exc: Exception) -> str:
    """Map raw httpx / network exceptions to short, user-readable messages."""
    s = str(exc).lower()
    if "403" in s or "forbidden" in s:
        return "This page blocked our request (403 Forbidden). Try a page that is publicly accessible without login."
    if "401" in s or "unauthorized" in s:
        return "This page requires authentication (401 Unauthorized). Only public pages can be ingested."
    if "404" in s or "not found" in s:
        return "Page not found (404). Please check the URL and try again."
    if "429" in s or "too many" in s:
        return "The website rate-limited our request. Please wait a moment and try again."
    if "timeout" in s or "timed out" in s:
        return "The page took too long to respond. Try a different URL or check your connection."
    if "ssl" in s or "certificate" in s:
        return "Could not establish a secure connection to this URL (SSL error)."
    if "connect" in s or "network" in s or "connection" in s:
        return "Could not reach this URL. Make sure the address is correct and the site is online."
    if "no content" in s or "empty" in s:
        return "No readable content found on this page."
    return "Could not ingest this URL. The page may be behind a login, bot-protected, or temporarily unavailable."


@router.post("/ingest/url", summary="Scrape a URL for ingestion")
async def ingest_url(
    request: URLIngestRequest,
    user: CurrentUser = Depends(require_ingest),
):
    if not user.is_admin:
        await _check_quota(user.user_id)
    url_str = str(request.url)
    with langfuse.start_as_current_observation(
        name="ingest-url",
        as_type="span",
        input={"url": url_str, "user_id": user.user_id},
    ) as span:
        try:
            pipeline = IngestionPipeline()
            result = await pipeline.ingest_url(url_str, user_id=user.user_id)
            span.update(output={"chunks_stored": result["chunks_stored"]})
        except Exception as e:
            logger.error(f"URL ingestion failed: {e}")
            span.update(level="ERROR", status_message=str(e))
            friendly = _url_error_message(e)
            raise HTTPException(status_code=422, detail=friendly)

    return {"status": "ingested", **result}


@router.post("/ingest/text", summary="Ingest raw text directly")
async def ingest_text(
    request: TextIngestRequest,
    user: CurrentUser = Depends(require_ingest),
):
    if not user.is_admin:
        await _check_quota(user.user_id)
    with langfuse.start_as_current_observation(
        name="ingest-text",
        as_type="span",
        input={"source": request.source, "length": len(request.content), "user_id": user.user_id},
    ) as span:
        try:
            pipeline = IngestionPipeline()
            result = await pipeline.ingest_text(request.content, request.source, user_id=user.user_id)
            span.update(output={"chunks_stored": result["chunks_stored"]})
        except Exception as e:
            logger.error(f"Text ingestion failed: {e}")
            span.update(level="ERROR", status_message=str(e))
            raise HTTPException(status_code=500, detail=f"Failed to ingest text: {str(e)}")

    return {"status": "ingested", **result}
