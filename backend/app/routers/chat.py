from datetime import datetime, timezone
import json
import sqlite3
import uuid
from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from ..database import get_db
from ..security import get_current_user
from ..services.ai_service import generate_rag_answer
from ..services.rag_engine import retrieve_relevant_chunks

router = APIRouter(prefix="/chat", tags=["AI Chat"])


class ChatMessageRequest(BaseModel):
    message: str = Field(min_length=1, max_length=4000)
    documentIds: list[str] | None = None


def _serialize_message(row: sqlite3.Row) -> dict:
    return {
        "id": row["id"],
        "sender": row["sender"],
        "text": row["text"],
        "sources": json.loads(row["sources_json"]),
        "timestamp": row["timestamp_label"],
        "createdAt": row["created_at"],
    }


def _build_context_panel(
    db: sqlite3.Connection,
    user_id: str,
    document_ids: list[str] | None = None,
    retrieved_count: int = 0,
) -> dict:
    docs = db.execute(
        "SELECT id, name FROM documents WHERE user_id = ? ORDER BY created_at DESC",
        (user_id,),
    ).fetchall()
    if document_ids:
        selected_docs = [d["name"] for d in docs if d["id"] in document_ids]
    else:
        selected_docs = [d["name"] for d in docs]

    topics = db.execute(
        "SELECT name FROM topics WHERE user_id = ? ORDER BY created_at DESC LIMIT 8",
        (user_id,),
    ).fetchall()
    total_chunks = db.execute(
        "SELECT COUNT(*) AS cnt FROM document_chunks WHERE user_id = ?",
        (user_id,),
    ).fetchone()["cnt"]

    return {
        "selectedDocuments": selected_docs,
        "availableDocuments": [{"id": d["id"], "name": d["name"]} for d in docs],
        "retrievedSectionsCount": retrieved_count if retrieved_count else total_chunks,
        "topics": [t["name"] for t in topics],
    }


@router.get("/history")
def get_chat_history(
    current_user: dict = Depends(get_current_user),
    db: sqlite3.Connection = Depends(get_db),
):
    rows = db.execute(
        "SELECT * FROM chat_messages WHERE user_id = ? ORDER BY created_at ASC",
        (current_user["id"],),
    ).fetchall()
    return {
        "messages": [_serialize_message(r) for r in rows],
        "context": _build_context_panel(db, current_user["id"]),
    }


@router.delete("/history")
def clear_chat_history(
    current_user: dict = Depends(get_current_user),
    db: sqlite3.Connection = Depends(get_db),
):
    db.execute("DELETE FROM chat_messages WHERE user_id = ?", (current_user["id"],))
    return {"success": True}


@router.get("/context")
def get_chat_context(
    current_user: dict = Depends(get_current_user),
    db: sqlite3.Connection = Depends(get_db),
):
    return {"context": _build_context_panel(db, current_user["id"])}


@router.post("/message")
def send_chat_message(
    payload: ChatMessageRequest,
    current_user: dict = Depends(get_current_user),
    db: sqlite3.Connection = Depends(get_db),
):
    query = payload.message.strip()
    now_dt = datetime.now(timezone.utc)
    now_iso = now_dt.isoformat()
    time_label = datetime.now().strftime("%I:%M %p").lstrip("0")

    user_msg_id = f"msg-{uuid.uuid4().hex[:12]}"
    db.execute(
        """
        INSERT INTO chat_messages (
            id, user_id, sender, text, sources_json, document_ids_json, timestamp_label, created_at
        ) VALUES (?, ?, 'user', ?, '[]', ?, ?, ?)
        """,
        (
            user_msg_id,
            current_user["id"],
            query,
            json.dumps(payload.documentIds or []),
            time_label,
            now_iso,
        ),
    )

    chunks = retrieve_relevant_chunks(
        db=db,
        user_id=current_user["id"],
        query=query,
        top_k=5,
        document_ids=payload.documentIds or None,
    )

    answer_text, sources = generate_rag_answer(
        query=query,
        chunks=chunks,
        response_style=current_user.get("aiResponseStyle", "Balanced"),
        show_sources=current_user.get("showSourcesToggle", True),
    )

    ai_iso = datetime.now(timezone.utc).isoformat()
    ai_msg_id = f"msg-{uuid.uuid4().hex[:12]}"
    db.execute(
        """
        INSERT INTO chat_messages (
            id, user_id, sender, text, sources_json, document_ids_json, timestamp_label, created_at
        ) VALUES (?, ?, 'ai', ?, ?, ?, ?, ?)
        """,
        (
            ai_msg_id,
            current_user["id"],
            answer_text,
            json.dumps(sources),
            json.dumps(payload.documentIds or []),
            time_label,
            ai_iso,
        ),
    )

    user_row = db.execute("SELECT * FROM chat_messages WHERE id = ?", (user_msg_id,)).fetchone()
    ai_row = db.execute("SELECT * FROM chat_messages WHERE id = ?", (ai_msg_id,)).fetchone()

    return {
        "userMessage": _serialize_message(user_row),
        "aiMessage": _serialize_message(ai_row),
        "context": _build_context_panel(
            db,
            current_user["id"],
            document_ids=payload.documentIds,
            retrieved_count=len(chunks),
        ),
    }
