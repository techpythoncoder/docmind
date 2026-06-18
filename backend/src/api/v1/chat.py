"""Chat sessions API — list, fetch history, delete."""
from fastapi import APIRouter, Depends, HTTPException

from src.core.auth import CurrentUser, require_query
from src.storage.postgres import get_sessions, get_chat_history, count_chat_messages, delete_session, session_belongs_to_user

router = APIRouter()


@router.get("/chat/sessions", summary="List all chat sessions for the current user")
async def list_sessions(user: CurrentUser = Depends(require_query)):
    sessions = await get_sessions(user.user_id)
    return {"sessions": sessions}


@router.get("/chat/history", summary="Get messages for a session")
async def history(
    session_id: str,
    offset: int = 0,
    limit: int = 20,
    user: CurrentUser = Depends(require_query),
):
    if not await session_belongs_to_user(session_id, user.user_id):
        raise HTTPException(status_code=404, detail="Session not found")
    messages = await get_chat_history(session_id, limit=limit, offset=offset)
    total = await count_chat_messages(session_id)
    return {"messages": messages, "total": total}


@router.delete("/chat/sessions/{session_id}", summary="Delete a session and its messages")
async def remove_session(session_id: str, user: CurrentUser = Depends(require_query)):
    ok = await delete_session(session_id, user.user_id)
    if not ok:
        raise HTTPException(status_code=404, detail="Session not found")
    return {"status": "deleted"}
