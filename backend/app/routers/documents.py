from datetime import datetime, timezone
import json
from pathlib import Path
import re
import sqlite3
import uuid
from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile, status

from ..config import settings
from ..database import get_db
from ..security import get_current_user
from ..services.document_parser import parse_document
from ..services.ai_service import enhance_topic_with_llm
from ..services.rag_engine import chunk_sections, extract_topic_metadata

router = APIRouter(prefix="/documents", tags=["Documents"])

ALLOWED_EXTENSIONS = {".pdf", ".pptx", ".docx", ".txt", ".md"}
MAX_FILE_BYTES = 15 * 1024 * 1024  # 15 MB


def _format_size(size_bytes: int) -> str:
    if size_bytes < 1024:
        return f"{size_bytes} B"
    if size_bytes < 1024 * 1024:
        return f"{size_bytes / 1024:.1f} KB"
    return f"{size_bytes / (1024 * 1024):.1f} MB"


def _format_relative_time(iso_str: str) -> str:
    try:
        dt = datetime.fromisoformat(iso_str)
        diff = datetime.now(timezone.utc) - dt
        secs = int(diff.total_seconds())
        if secs < 60:
            return "Just now"
        if secs < 3600:
            return f"{secs // 60}m ago"
        if secs < 86400:
            return f"{secs // 3600}h ago"
        return dt.strftime("%b %d, %Y")
    except Exception:
        return "Recently"


def serialize_document(row: sqlite3.Row) -> dict:
    return {
        "id": row["id"],
        "name": row["name"],
        "type": row["file_type"],
        "size": row["size_display"],
        "sizeBytes": row["size_bytes"],
        "pages": row["pages"],
        "uploadedAt": _format_relative_time(row["created_at"]),
        "createdAt": row["created_at"],
        "status": row["status"],
        "subject": row["subject"],
        "extractedPreview": row["extracted_preview"],
    }


def serialize_topic(row: sqlite3.Row) -> dict:
    return {
        "id": row["id"],
        "documentId": row["document_id"],
        "name": row["name"],
        "subject": row["subject"],
        "topicsCount": row["topics_count"],
        "progress": row["progress"],
        "icon": row["icon"],
        "overview": row["overview"],
        "keyConcepts": json.loads(row["key_concepts_json"]),
        "importantTerms": json.loads(row["important_terms_json"]),
        "relatedDocsCount": row["related_docs_count"],
        "createdAt": row["created_at"],
    }


@router.get("")
def list_documents(
    current_user: dict = Depends(get_current_user),
    db: sqlite3.Connection = Depends(get_db),
):
    rows = db.execute(
        "SELECT * FROM documents WHERE user_id = ? ORDER BY created_at DESC",
        (current_user["id"],),
    ).fetchall()
    return {"documents": [serialize_document(r) for r in rows]}


@router.post("/upload", status_code=status.HTTP_201_CREATED)
async def upload_document(
    file: UploadFile = File(...),
    subject: str = Form(default=""),
    current_user: dict = Depends(get_current_user),
    db: sqlite3.Connection = Depends(get_db),
):
    filename = file.filename or "untitled.txt"
    ext = Path(filename).suffix.lower()
    if ext not in ALLOWED_EXTENSIONS:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Unsupported file format '{ext}'. Supported: PDF, PPTX, DOCX, TXT, MD.",
        )

    content = await file.read()
    size_bytes = len(content)
    if size_bytes == 0:
        raise HTTPException(status_code=400, detail="Uploaded file is empty.")
    if size_bytes > MAX_FILE_BYTES:
        raise HTTPException(status_code=400, detail="File exceeds 15 MB maximum size.")

    doc_id = f"doc-{uuid.uuid4().hex[:12]}"
    safe_name = re.sub(r"[^A-Za-z0-9._\-]", "_", Path(filename).name)
    user_dir = Path(settings.upload_dir) / current_user["id"]
    user_dir.mkdir(parents=True, exist_ok=True)
    saved_path = user_dir / f"{doc_id}_{safe_name}"
    saved_path.write_bytes(content)

    try:
        parsed = parse_document(saved_path, filename)
    except Exception as exc:
        if saved_path.exists():
            saved_path.unlink(missing_ok=True)
        raise HTTPException(
            status_code=422,
            detail=f"Could not extract text from '{filename}': {exc}",
        ) from exc

    resolved_subject = subject.strip() or parsed.subject_guess
    now = datetime.now(timezone.utc).isoformat()

    db.execute(
        """
        INSERT INTO documents (
            id, user_id, name, file_type, size_bytes, size_display, pages,
            status, subject, extracted_preview, full_text, storage_path, created_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, 'Processed', ?, ?, ?, ?, ?)
        """,
        (
            doc_id,
            current_user["id"],
            filename,
            parsed.file_type,
            size_bytes,
            _format_size(size_bytes),
            parsed.pages,
            resolved_subject,
            parsed.preview,
            parsed.full_text,
            str(saved_path),
            now,
        ),
    )

    chunks = chunk_sections(parsed.sections)
    for chunk_idx, page_num, chunk_text in chunks:
        db.execute(
            """
            INSERT INTO document_chunks (id, document_id, user_id, doc_name, chunk_index, page_number, content)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                f"chk-{uuid.uuid4().hex[:12]}",
                doc_id,
                current_user["id"],
                filename,
                chunk_idx,
                page_num,
                chunk_text,
            ),
        )

    topic_meta = extract_topic_metadata(filename, parsed.full_text, resolved_subject)
    topic_meta = enhance_topic_with_llm(filename, parsed.full_text, topic_meta)
    topic_id = f"topic-{uuid.uuid4().hex[:10]}"
    db.execute(
        """
        INSERT INTO topics (
            id, user_id, document_id, name, subject, topics_count, progress,
            icon, overview, key_concepts_json, important_terms_json, related_docs_count, created_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1, ?)
        """,
        (
            topic_id,
            current_user["id"],
            doc_id,
            topic_meta["name"],
            topic_meta["subject"],
            topic_meta["topicsCount"],
            topic_meta["progress"],
            topic_meta["icon"],
            topic_meta["overview"],
            json.dumps(topic_meta["keyConcepts"]),
            json.dumps(topic_meta["importantTerms"]),
            now,
        ),
    )

    db.execute(
        """
        INSERT INTO notifications (id, user_id, title, message, is_read, created_at)
        VALUES (?, ?, ?, ?, 0, ?)
        """,
        (
            f"notif-{uuid.uuid4().hex[:10]}",
            current_user["id"],
            "Document Indexed",
            f"'{filename}' ({len(chunks)} RAG sections) is ready for AI Chat, Quizzes, and Flashcards.",
            now,
        ),
    )

    doc_row = db.execute("SELECT * FROM documents WHERE id = ?", (doc_id,)).fetchone()
    topic_row = db.execute("SELECT * FROM topics WHERE id = ?", (topic_id,)).fetchone()
    return {
        "document": serialize_document(doc_row),
        "topic": serialize_topic(topic_row),
        "chunksIndexed": len(chunks),
    }


@router.get("/{doc_id}")
def get_document(
    doc_id: str,
    current_user: dict = Depends(get_current_user),
    db: sqlite3.Connection = Depends(get_db),
):
    row = db.execute(
        "SELECT * FROM documents WHERE id = ? AND user_id = ?",
        (doc_id, current_user["id"]),
    ).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Document not found")
    data = serialize_document(row)
    data["fullText"] = row["full_text"]
    return {"document": data}


@router.delete("/{doc_id}")
def delete_document(
    doc_id: str,
    current_user: dict = Depends(get_current_user),
    db: sqlite3.Connection = Depends(get_db),
):
    row = db.execute(
        "SELECT * FROM documents WHERE id = ? AND user_id = ?",
        (doc_id, current_user["id"]),
    ).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Document not found")

    storage_path = Path(row["storage_path"])
    if storage_path.exists():
        storage_path.unlink(missing_ok=True)

    db.execute("DELETE FROM topics WHERE document_id = ? AND user_id = ?", (doc_id, current_user["id"]))
    db.execute("DELETE FROM documents WHERE id = ? AND user_id = ?", (doc_id, current_user["id"]))
    return {"success": True, "id": doc_id}
