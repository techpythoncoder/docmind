from fastapi import APIRouter

from src.api.v1 import auth, ingest, query, documents, chat, oauth

api_router = APIRouter()

api_router.include_router(auth.router, prefix="/api/v1", tags=["Auth"])
api_router.include_router(oauth.router, prefix="/api/v1", tags=["OAuth"])
api_router.include_router(ingest.router, prefix="/api/v1", tags=["Ingestion"])
api_router.include_router(query.router, prefix="/api/v1", tags=["Query"])
api_router.include_router(documents.router, prefix="/api/v1", tags=["Documents"])
api_router.include_router(chat.router, prefix="/api/v1", tags=["Chat"])
