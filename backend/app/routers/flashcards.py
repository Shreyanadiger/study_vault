from datetime import datetime, timezone
import sqlite3
import uuid
from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field

from ..database import get_db
from ..security import get_current_user
from ..services.ai_service import generate_flashcards_from_context
from ..services.rag_engine import retrieve_relevant_chunks

router = APIRouter(prefix="/flashcards", tags=["Flashcards"])


class GenerateFlashcardsRequest(BaseModel):
    subject: str = "All"
    count: int = Field(default=6, ge=1, le=20)
    documentId: str | None = None


class CreateFlashcardRequest(BaseModel):
    subject: str = Field(min_length=1, max_length=120)
    front: str = Field(min_length=1, max_length=1000)
    back: str = Field(min_length=1, max_length=2000)


class UpdateFlashcardRequest(BaseModel):
    mastered: bool | None = None
    front: str | None = None
    back: str | None = None


def _serialize_card(row: sqlite3.Row) -> dict:
    return {
        "id": row["id"],
        "documentId": row["document_id"],
        "subject": row["subject"],
        "front": row["front"],
        "back": row["back"],
        "mastered": bool(row["mastered"]),
        "createdAt": row["created_at"],
    }


@router.get("")
def list_flashcards(
    subject: str | None = Query(default=None),
    current_user: dict = Depends(get_current_user),
    db: sqlite3.Connection = Depends(get_db),
):
    if subject and subject != "All":
        rows = db.execute(
            "SELECT * FROM flashcards WHERE user_id = ? AND LOWER(subject) = LOWER(?) ORDER BY created_at DESC",
            (current_user["id"], subject),
        ).fetchall()
    else:
        rows = db.execute(
            "SELECT * FROM flashcards WHERE user_id = ? ORDER BY created_at DESC",
            (current_user["id"],),
        ).fetchall()
    return {"flashcards": [_serialize_card(r) for r in rows]}


@router.post("/generate", status_code=status.HTTP_201_CREATED)
def generate_flashcards(
    payload: GenerateFlashcardsRequest,
    current_user: dict = Depends(get_current_user),
    db: sqlite3.Connection = Depends(get_db),
):
    doc_ids = [payload.documentId] if payload.documentId else None
    query = payload.subject if payload.subject != "All" else "key definitions concepts principles"
    chunks = retrieve_relevant_chunks(
        db=db,
        user_id=current_user["id"],
        query=query,
        top_k=12,
        document_ids=doc_ids,
    )

    resolved_subject = payload.subject
    if resolved_subject == "All" and chunks:
        doc_row = db.execute(
            "SELECT subject FROM documents WHERE id = ?",
            (chunks[0]["document_id"],),
        ).fetchone()
        if doc_row:
            resolved_subject = doc_row["subject"]

    existing_rows = db.execute(
        "SELECT front FROM flashcards WHERE user_id = ?",
        (current_user["id"],),
    ).fetchall()
    existing_fronts = {r["front"].strip().lower() for r in existing_rows}

    generated = generate_flashcards_from_context(
        subject=resolved_subject,
        count=payload.count + len(existing_fronts),
        chunks=chunks,
    )
    fresh = [item for item in generated if item["front"].strip().lower() not in existing_fronts]
    if not fresh:
        fresh = generated
    fresh = fresh[: payload.count]

    now = datetime.now(timezone.utc).isoformat()
    created_cards: list[dict] = []
    for item in fresh:
        card_id = f"fc-{uuid.uuid4().hex[:12]}"
        db.execute(
            """
            INSERT INTO flashcards (id, user_id, document_id, subject, front, back, mastered, created_at)
            VALUES (?, ?, ?, ?, ?, ?, 0, ?)
            """,
            (
                card_id,
                current_user["id"],
                payload.documentId or (chunks[0]["document_id"] if chunks else None),
                item["subject"],
                item["front"],
                item["back"],
                now,
            ),
        )
        row = db.execute("SELECT * FROM flashcards WHERE id = ?", (card_id,)).fetchone()
        created_cards.append(_serialize_card(row))

    return {"flashcards": created_cards}


@router.post("", status_code=status.HTTP_201_CREATED)
def create_flashcard(
    payload: CreateFlashcardRequest,
    current_user: dict = Depends(get_current_user),
    db: sqlite3.Connection = Depends(get_db),
):
    card_id = f"fc-{uuid.uuid4().hex[:12]}"
    now = datetime.now(timezone.utc).isoformat()
    db.execute(
        """
        INSERT INTO flashcards (id, user_id, document_id, subject, front, back, mastered, created_at)
        VALUES (?, ?, NULL, ?, ?, ?, 0, ?)
        """,
        (card_id, current_user["id"], payload.subject.strip(), payload.front.strip(), payload.back.strip(), now),
    )
    row = db.execute("SELECT * FROM flashcards WHERE id = ?", (card_id,)).fetchone()
    return {"flashcard": _serialize_card(row)}


@router.patch("/{card_id}")
def update_flashcard(
    card_id: str,
    payload: UpdateFlashcardRequest,
    current_user: dict = Depends(get_current_user),
    db: sqlite3.Connection = Depends(get_db),
):
    row = db.execute(
        "SELECT * FROM flashcards WHERE id = ? AND user_id = ?",
        (card_id, current_user["id"]),
    ).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Flashcard not found")

    db.execute(
        """
        UPDATE flashcards
        SET mastered = ?, front = ?, back = ?
        WHERE id = ? AND user_id = ?
        """,
        (
            int(payload.mastered) if payload.mastered is not None else row["mastered"],
            payload.front.strip() if payload.front is not None else row["front"],
            payload.back.strip() if payload.back is not None else row["back"],
            card_id,
            current_user["id"],
        ),
    )
    updated = db.execute("SELECT * FROM flashcards WHERE id = ?", (card_id,)).fetchone()
    return {"flashcard": _serialize_card(updated)}


@router.delete("/{card_id}")
def delete_flashcard(
    card_id: str,
    current_user: dict = Depends(get_current_user),
    db: sqlite3.Connection = Depends(get_db),
):
    cur = db.execute(
        "DELETE FROM flashcards WHERE id = ? AND user_id = ?",
        (card_id, current_user["id"]),
    )
    if cur.rowcount == 0:
        raise HTTPException(status_code=404, detail="Flashcard not found")
    return {"success": True, "id": card_id}
