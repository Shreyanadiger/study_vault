import sqlite3
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from ..database import get_db
from ..security import get_current_user
from .documents import serialize_topic

router = APIRouter(prefix="/topics", tags=["Topics"])


class TopicProgressUpdate(BaseModel):
    progress: int = Field(ge=0, le=100)


@router.get("")
def list_topics(
    current_user: dict = Depends(get_current_user),
    db: sqlite3.Connection = Depends(get_db),
):
    rows = db.execute(
        "SELECT * FROM topics WHERE user_id = ? ORDER BY created_at DESC",
        (current_user["id"],),
    ).fetchall()
    return {"topics": [serialize_topic(r) for r in rows]}


@router.get("/{topic_id}")
def get_topic(
    topic_id: str,
    current_user: dict = Depends(get_current_user),
    db: sqlite3.Connection = Depends(get_db),
):
    row = db.execute(
        "SELECT * FROM topics WHERE id = ? AND user_id = ?",
        (topic_id, current_user["id"]),
    ).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Topic not found")
    return {"topic": serialize_topic(row)}


@router.patch("/{topic_id}")
def update_topic_progress(
    topic_id: str,
    payload: TopicProgressUpdate,
    current_user: dict = Depends(get_current_user),
    db: sqlite3.Connection = Depends(get_db),
):
    row = db.execute(
        "SELECT * FROM topics WHERE id = ? AND user_id = ?",
        (topic_id, current_user["id"]),
    ).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Topic not found")

    db.execute(
        "UPDATE topics SET progress = ? WHERE id = ? AND user_id = ?",
        (payload.progress, topic_id, current_user["id"]),
    )
    updated = db.execute("SELECT * FROM topics WHERE id = ?", (topic_id,)).fetchone()
    return {"topic": serialize_topic(updated)}
