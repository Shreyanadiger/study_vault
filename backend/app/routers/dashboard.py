import sqlite3
from fastapi import APIRouter, Depends, Query

from ..database import get_db
from ..security import get_current_user
from .documents import serialize_document, serialize_topic

router = APIRouter(tags=["Dashboard & Search"])


@router.get("/dashboard")
def get_dashboard(
    current_user: dict = Depends(get_current_user),
    db: sqlite3.Connection = Depends(get_db),
):
    docs_rows = db.execute(
        "SELECT * FROM documents WHERE user_id = ? ORDER BY created_at DESC",
        (current_user["id"],),
    ).fetchall()
    topic_rows = db.execute(
        "SELECT * FROM topics WHERE user_id = ? ORDER BY created_at DESC",
        (current_user["id"],),
    ).fetchall()
    flashcards_count = db.execute(
        "SELECT COUNT(*) AS cnt FROM flashcards WHERE user_id = ?",
        (current_user["id"],),
    ).fetchone()["cnt"]
    avg_row = db.execute(
        "SELECT AVG(score_percentage) AS avg_score FROM quiz_attempts WHERE user_id = ?",
        (current_user["id"],),
    ).fetchone()
    avg_score = f"{round(avg_row['avg_score'])}%" if avg_row and avg_row["avg_score"] is not None else "0%"

    return {
        "stats": {
            "documentsCount": len(docs_rows),
            "topicsCount": len(topic_rows),
            "quizScore": avg_score,
            "flashcardsCount": flashcards_count,
        },
        "recentDocuments": [serialize_document(r) for r in docs_rows[:5]],
        "topics": [serialize_topic(r) for r in topic_rows],
    }


@router.get("/notifications")
def list_notifications(
    current_user: dict = Depends(get_current_user),
    db: sqlite3.Connection = Depends(get_db),
):
    rows = db.execute(
        "SELECT * FROM notifications WHERE user_id = ? ORDER BY created_at DESC LIMIT 20",
        (current_user["id"],),
    ).fetchall()
    return {
        "notifications": [
            {
                "id": r["id"],
                "title": r["title"],
                "message": r["message"],
                "isRead": bool(r["is_read"]),
                "createdAt": r["created_at"],
            }
            for r in rows
        ],
        "unreadCount": sum(1 for r in rows if not r["is_read"]),
    }


@router.post("/notifications/read")
def mark_notifications_read(
    current_user: dict = Depends(get_current_user),
    db: sqlite3.Connection = Depends(get_db),
):
    db.execute(
        "UPDATE notifications SET is_read = 1 WHERE user_id = ?",
        (current_user["id"],),
    )
    return {"success": True}


@router.get("/search")
def global_search(
    q: str = Query(default="", max_length=200),
    current_user: dict = Depends(get_current_user),
    db: sqlite3.Connection = Depends(get_db),
):
    term = f"%{q.strip()}%"
    if not q.strip():
        return {"documents": [], "topics": [], "flashcards": []}

    docs = db.execute(
        "SELECT * FROM documents WHERE user_id = ? AND (name LIKE ? OR subject LIKE ? OR full_text LIKE ?) LIMIT 10",
        (current_user["id"], term, term, term),
    ).fetchall()
    topics = db.execute(
        "SELECT * FROM topics WHERE user_id = ? AND (name LIKE ? OR subject LIKE ? OR overview LIKE ?) LIMIT 10",
        (current_user["id"], term, term, term),
    ).fetchall()
    cards = db.execute(
        "SELECT id, subject, front, back FROM flashcards WHERE user_id = ? AND (front LIKE ? OR back LIKE ? OR subject LIKE ?) LIMIT 10",
        (current_user["id"], term, term, term),
    ).fetchall()

    return {
        "documents": [serialize_document(d) for d in docs],
        "topics": [serialize_topic(t) for t in topics],
        "flashcards": [dict(c) for c in cards],
    }
