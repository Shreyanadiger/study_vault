import os
from pathlib import Path
import tempfile
import pytest
from fastapi.testclient import TestClient

# Configure isolated temp DB & upload directory before importing app
_tmp_dir = tempfile.mkdtemp(prefix="studyvault_test_")
os.environ["DATABASE_PATH"] = str(Path(_tmp_dir) / "test.db")
os.environ["UPLOAD_DIR"] = str(Path(_tmp_dir) / "uploads")
os.environ["GEMINI_API_KEY"] = ""
os.environ["OPENAI_API_KEY"] = ""

from app.main import app  # noqa: E402
from app.database import init_db  # noqa: E402


@pytest.fixture(scope="module")
def client():
    init_db()
    with TestClient(app) as c:
        yield c


def _auth_headers(client: TestClient, email: str = "student@studyvault.ai"):
    reg = client.post(
        "/api/auth/register",
        json={"name": "Test Student", "email": email, "password": "password123"},
    )
    if reg.status_code == 201:
        token = reg.json()["token"]
    else:
        login = client.post(
            "/api/auth/login",
            json={"email": email, "password": "password123"},
        )
        assert login.status_code == 200
        token = login.json()["token"]
    return {"Authorization": f"Bearer {token}"}


def test_health(client: TestClient):
    resp = client.get("/api/health")
    assert resp.status_code == 200
    assert resp.json()["status"] == "ok"


def test_auth_and_profile_flow(client: TestClient):
    headers = _auth_headers(client, "alice@university.edu")

    me = client.get("/api/auth/me", headers=headers)
    assert me.status_code == 200
    assert me.json()["user"]["email"] == "alice@university.edu"

    upd = client.put(
        "/api/auth/profile",
        headers=headers,
        json={"course": "Data Science", "aiResponseStyle": "Detailed", "dailyGoalHours": 4.0},
    )
    assert upd.status_code == 200
    assert upd.json()["user"]["course"] == "Data Science"
    assert upd.json()["user"]["aiResponseStyle"] == "Detailed"

    demo = client.post("/api/auth/demo")
    assert demo.status_code == 200
    assert demo.json()["user"]["email"] == "shreya@university.edu"
    assert demo.json()["token"]


def test_end_to_end_study_workflow(client: TestClient):
    headers = _auth_headers(client, "bob@university.edu")

    sample_notes = (
        "Database Normalization Notes\n"
        "First Normal Form (1NF): A relation is in 1NF if every attribute contains only atomic values.\n"
        "Second Normal Form (2NF): Eliminates partial dependencies on a composite primary key.\n"
        "Third Normal Form (3NF): Removes transitive dependencies so non-key attributes depend only on the primary key.\n"
        "Boyce-Codd Normal Form (BCNF): Every determinant in a non-trivial functional dependency is a superkey.\n"
    ).encode("utf-8")

    upload = client.post(
        "/api/documents/upload",
        headers=headers,
        files={"file": ("DBMS_Normalization.txt", sample_notes, "text/plain")},
        data={"subject": "Database Management Systems"},
    )
    assert upload.status_code == 201
    doc = upload.json()["document"]
    topic = upload.json()["topic"]
    assert doc["name"] == "DBMS_Normalization.txt"
    assert upload.json()["chunksIndexed"] >= 1
    assert topic["subject"] == "Database Management Systems"

    # Topic details
    topic_resp = client.get(f"/api/topics/{topic['id']}", headers=headers)
    assert topic_resp.status_code == 200
    assert len(topic_resp.json()["topic"]["keyConcepts"]) >= 1

    # RAG Chat
    chat_resp = client.post(
        "/api/chat/message",
        headers=headers,
        json={"message": "What is Boyce-Codd Normal Form?", "documentIds": [doc["id"]]},
    )
    assert chat_resp.status_code == 200
    ai_msg = chat_resp.json()["aiMessage"]
    assert "BCNF" in ai_msg["text"] or "superkey" in ai_msg["text"].lower()
    assert len(ai_msg["sources"]) >= 1
    assert ai_msg["sources"][0]["docName"] == "DBMS_Normalization.txt"

    # Quiz generate & submit
    quiz_resp = client.post(
        "/api/quiz/generate",
        headers=headers,
        json={
            "subject": "Database Management Systems",
            "topic": "Database Normalization",
            "difficulty": "Medium",
            "questionCount": 3,
        },
    )
    assert quiz_resp.status_code == 200
    quiz = quiz_resp.json()
    assert len(quiz["questions"]) >= 3
    for q in quiz["questions"]:
        assert len(q["options"]) == 4
        assert len(set(q["options"])) == 4
        assert "?" in q["question"]
        assert "eliminates the need to verify" not in " ".join(q["options"])

    answers = {str(i): q["correctAnswer"] for i, q in enumerate(quiz["questions"])}
    submit_resp = client.post(
        "/api/quiz/submit",
        headers=headers,
        json={"quizId": quiz["id"], "answers": answers, "timeTakenSeconds": 45},
    )
    assert submit_resp.status_code == 200
    result = submit_resp.json()
    assert result["scorePercentage"] == 100
    assert result["correctCount"] == len(quiz["questions"])

    # Flashcards generate & toggle mastered
    fc_gen = client.post(
        "/api/flashcards/generate",
        headers=headers,
        json={"subject": "Database Management Systems", "count": 3},
    )
    assert fc_gen.status_code == 201
    cards = fc_gen.json()["flashcards"]
    assert len(cards) >= 3
    for c in cards:
        assert "Explain the key takeaway from" not in c["front"]

    fc_patch = client.patch(
        f"/api/flashcards/{cards[0]['id']}",
        headers=headers,
        json={"mastered": True},
    )
    assert fc_patch.status_code == 200
    assert fc_patch.json()["flashcard"]["mastered"] is True

    # Study Planner generate & toggle day
    plan_gen = client.post(
        "/api/planner/generate",
        headers=headers,
        json={"examDate": "2026-12-20", "dailyHours": 3.0, "preference": "Balanced"},
    )
    assert plan_gen.status_code == 201
    plan = plan_gen.json()["studyPlan"]
    assert len(plan["days"]) >= 3

    day_toggle = client.patch(
        "/api/planner/days/1",
        headers=headers,
        json={"completed": True},
    )
    assert day_toggle.status_code == 200
    assert day_toggle.json()["studyPlan"]["days"][0]["completed"] is True

    # Dashboard & search & notifications
    dash = client.get("/api/dashboard", headers=headers)
    assert dash.status_code == 200
    assert dash.json()["stats"]["documentsCount"] == 1
    assert dash.json()["stats"]["quizScore"] == "100%"

    search = client.get("/api/search?q=BCNF", headers=headers)
    assert search.status_code == 200
    assert len(search.json()["documents"]) == 1

    # Delete document cleanup
    del_resp = client.delete(f"/api/documents/{doc['id']}", headers=headers)
    assert del_resp.status_code == 200
    assert client.get("/api/documents", headers=headers).json()["documents"] == []


def _make_minimal_pdf(text: str) -> bytes:
    stream = f"BT /F1 12 Tf 72 720 Td ({text}) Tj ET".encode("latin-1")
    objs = [
        b"1 0 obj << /Type /Catalog /Pages 2 0 R >> endobj\n",
        b"2 0 obj << /Type /Pages /Kids [3 0 R] /Count 1 >> endobj\n",
        b"3 0 obj << /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >> endobj\n",
        f"4 0 obj << /Length {len(stream)} >> stream\n".encode("latin-1") + stream + b"\nendstream endobj\n",
        b"5 0 obj << /Type /Font /Subtype /Type1 /BaseFont /Helvetica >> endobj\n",
    ]
    buf = bytearray(b"%PDF-1.4\n")
    offsets = []
    for obj in objs:
        offsets.append(len(buf))
        buf.extend(obj)
    xref_pos = len(buf)
    buf.extend(f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode("latin-1"))
    for off in offsets:
        buf.extend(f"{off:010d} 00000 n \n".encode("latin-1"))
    buf.extend(f"trailer << /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{xref_pos}\n%%EOF".encode("latin-1"))
    return bytes(buf)


def test_pdf_docx_pptx_uploads(client: TestClient):
    import io
    from docx import Document as DocxDoc
    from pptx import Presentation

    headers = _auth_headers(client, "formats@university.edu")

    # 1. PDF upload
    pdf_bytes = _make_minimal_pdf("Database Normalization: BCNF eliminates all redundancy in relational schemas.")
    pdf_up = client.post(
        "/api/documents/upload",
        headers=headers,
        files={"file": ("lecture_notes.pdf", pdf_bytes, "application/pdf")},
    )
    assert pdf_up.status_code == 201
    assert pdf_up.json()["document"]["type"] == "PDF"
    assert "BCNF" in pdf_up.json()["document"]["extractedPreview"]

    # 2. DOCX upload
    docx_buf = io.BytesIO()
    d = DocxDoc()
    d.add_paragraph("Machine Learning: Gradient Descent minimizes the loss function iteratively.")
    d.save(docx_buf)
    docx_up = client.post(
        "/api/documents/upload",
        headers=headers,
        files={"file": ("ml_notes.docx", docx_buf.getvalue(), "application/vnd.openxmlformats-officedocument.wordprocessingml.document")},
    )
    assert docx_up.status_code == 201
    assert docx_up.json()["document"]["type"] == "DOCX"
    assert "Gradient Descent" in docx_up.json()["document"]["extractedPreview"]

    # 3. PPTX upload
    pptx_buf = io.BytesIO()
    prs = Presentation()
    slide = prs.slides.add_slide(prs.slide_layouts[1])
    slide.shapes.title.text = "Computer Networks OSI Model"
    slide.placeholders[1].text = "Transport Layer uses TCP and UDP protocols."
    prs.save(pptx_buf)
    pptx_up = client.post(
        "/api/documents/upload",
        headers=headers,
        files={"file": ("networks_slides.pptx", pptx_buf.getvalue(), "application/vnd.openxmlformats-officedocument.presentationml.presentation")},
    )
    assert pptx_up.status_code == 201
    assert pptx_up.json()["document"]["type"] == "PPTX"
    assert "TCP" in pptx_up.json()["document"]["extractedPreview"]

