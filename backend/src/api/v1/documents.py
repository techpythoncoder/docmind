"""
Documents API — list and delete user-scoped documents stored in Qdrant.

Rules:
  admin  → sees all users' documents, can delete any
  user   → sees only their own, can only delete their own
  viewer → sees only their own, cannot delete
"""
import os
from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel

from src.core.auth import CurrentUser, require_query, require_ingest
from src.core.config import settings
from src.retrieval.vector_store import QdrantStore
from src.storage.b2 import generate_presigned_url, delete_file as b2_delete, download_file as b2_download

router = APIRouter()
_vector_store = QdrantStore()


def _display_name(source: str, doc_type: str) -> str:
    if doc_type in ("pdf", "docx", "doc"):
        name = os.path.basename(source)
        if name.startswith("docmind_"):          # strip legacy /tmp/docmind_ prefix
            name = name[len("docmind_"):]
        return name
    return source


@router.get("/documents", summary="List documents accessible to the current user")
async def list_documents(user: CurrentUser = Depends(require_query)):
    user_filter = None if user.is_admin else {"user_id": user.user_id}
    docs = await _vector_store.list_documents(user_filter=user_filter)

    doc_list = [
        {
            "source": d["source"],
            "display_name": _display_name(d["source"], d["doc_type"]),
            "doc_type": d["doc_type"],
            "chunk_count": d["chunk_count"],
            "owner": d["user_id"] if user.is_admin else None,
        }
        for d in docs
    ]

    # Storage quota — only meaningful for non-admin users
    storage = None
    if not user.is_admin:
        used = await _vector_store.count(filters={"user_id": user.user_id})
        storage = {
            "used_chunks": used,
            "max_chunks": settings.MAX_CHUNKS_PER_USER,
            "used_pct": round(used / settings.MAX_CHUNKS_PER_USER * 100, 1),
        }

    return {"documents": doc_list, "storage": storage}


@router.get("/documents/file", summary="Redirect to a presigned B2 URL for the file")
async def get_document_file(source: str, user: CurrentUser = Depends(require_query)):
    user_filter = None if user.is_admin else {"user_id": user.user_id}
    docs = await _vector_store.list_documents(user_filter=user_filter)
    if not any(d["source"] == source for d in docs):
        raise HTTPException(status_code=404, detail="Document not found or access denied")

    # Return presigned URL as JSON — frontend uses it directly in the iframe
    # (a redirect would forward the Authorization header to B2, which rejects it)
    presigned_url = await generate_presigned_url(source, expires_in=3600)
    return {"url": presigned_url}


@router.get("/documents/raw", summary="Proxy-download raw file bytes from B2 (avoids browser CORS on direct B2 URLs)")
async def download_document_raw(source: str, user: CurrentUser = Depends(require_query)):
    user_filter = None if user.is_admin else {"user_id": user.user_id}
    docs = await _vector_store.list_documents(user_filter=user_filter)
    if not any(d["source"] == source for d in docs):
        raise HTTPException(status_code=404, detail="Document not found or access denied")

    data = await b2_download(source)
    ext = source.rsplit(".", 1)[-1].lower()
    content_types = {
        "pdf":  "application/pdf",
        "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        "doc":  "application/msword",
    }
    return Response(
        content=data,
        media_type=content_types.get(ext, "application/octet-stream"),
        headers={"Content-Disposition": f'inline; filename="{os.path.basename(source)}"'},
    )


@router.get("/documents/preview", summary="Get text content of a document's chunks")
async def preview_document(source: str, user: CurrentUser = Depends(require_query)):
    user_filter = None if user.is_admin else {"user_id": user.user_id}
    docs = await _vector_store.list_documents(user_filter=user_filter)
    if not any(d["source"] == source for d in docs):
        raise HTTPException(status_code=404, detail="Document not found or access denied")

    chunks = await _vector_store.get_chunks_by_source(source, user_filter=user_filter)
    return {"source": source, "chunks": chunks}


class DeleteRequest(BaseModel):
    source: str


@router.delete("/documents", summary="Delete a document and all its chunks")
async def delete_document(
    body: DeleteRequest,
    user: CurrentUser = Depends(require_ingest),
):
    user_filter = None if user.is_admin else {"user_id": user.user_id}

    docs = await _vector_store.list_documents(user_filter=user_filter)
    if not any(d["source"] == body.source for d in docs):
        raise HTTPException(status_code=404, detail="Document not found or access denied")

    # Delete from Qdrant and B2
    await _vector_store.delete_document(body.source, user_filter=user_filter)
    try:
        await b2_delete(body.source)
    except Exception:
        pass  # file may not exist in B2 (legacy local-only uploads)

    return {"status": "deleted", "source": body.source}
