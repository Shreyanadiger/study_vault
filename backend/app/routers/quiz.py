from datetime import datetime, timezone
import json
import sqlite3
import uuid
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from ..database import get_db
from ..security import get_current_user
from ..services.ai_service import generate_quiz_questions
from ..services.rag_engine import retrieve_relevant_chunks

router = APIRouter(prefix="/quiz", tags=["Quiz"])


class GenerateQuizRequest(BaseModel):
    subject: str = "Database Management Systems"
    topic: str = "General"
    difficulty: str = "Medium"
    questionCount: int = Field(default=5, ge=1, le=20)
    documentIds: list[str] | None = None


class SubmitQuizRequest(BaseModel):
    quizId: str
    answers: dict[str, int] = Field(default_factory=dict)
    timeTakenSeconds: int = 0


def _format_duration(seconds: int) -> str:
    seconds = max(0, seconds)
    mins, secs = divmod(seconds, 60)
    return f"{mins}m {secs}s"


@router.post("/generate")
def generate_quiz(
    payload: GenerateQuizRequest,
    current_user: dict = Depends(get_current_user),
    db: sqlite3.Connection = Depends(get_db),
):
    query_str = f"{payload.subject} {payload.topic}".strip()
    chunks = retrieve_relevant_chunks(
        db=db,
        user_id=current_user["id"],
        query=query_str,
        top_k=12,
        document_ids=payload.documentIds or None,
    )
    if not chunks:
        # Fallback to any uploaded chunks belonging to the user
        rows = db.execute(
            "SELECT id, document_id, doc_name, page_number, content FROM document_chunks WHERE user_id = ? LIMIT 12",
            (current_user["id"],),
        ).fetchall()
        chunks = [
            {
                "id": r["id"],
                "document_id": r["document_id"],
                "doc_name": r["doc_name"],
                "page_number": r["page_number"],
                "content": r["content"],
                "score": 0.5,
            }
            for r in rows
        ]

    questions = generate_quiz_questions(
        subject=payload.subject,
        topic=payload.topic,
        difficulty=payload.difficulty,
        question_count=payload.questionCount,
        chunks=chunks,
    )

    quiz_id = f"quiz-{uuid.uuid4().hex[:12]}"
    title = f"{payload.subject} — {payload.topic} Quiz"
    now = datetime.now(timezone.utc).isoformat()

    db.execute(
        """
        INSERT INTO quizzes (id, user_id, title, subject, topic, difficulty, questions_json, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            quiz_id,
            current_user["id"],
            title,
            payload.subject,
            payload.topic,
            payload.difficulty,
            json.dumps(questions),
            now,
        ),
    )

    return {
        "id": quiz_id,
        "title": title,
        "subject": payload.subject,
        "topic": payload.topic,
        "difficulty": payload.difficulty,
        "questionsCount": len(questions),
        "questions": questions,
    }


@router.post("/submit")
def submit_quiz(
    payload: SubmitQuizRequest,
    current_user: dict = Depends(get_current_user),
    db: sqlite3.Connection = Depends(get_db),
):
    quiz_row = db.execute(
        "SELECT * FROM quizzes WHERE id = ? AND user_id = ?",
        (payload.quizId, current_user["id"]),
    ).fetchone()
    if quiz_row is None:
        raise HTTPException(status_code=404, detail="Quiz not found")

    questions = json.loads(quiz_row["questions_json"])
    total_count = len(questions)
    correct_count = 0
    weak_topics: list[str] = []
    review: list[dict] = []

    for idx, q in enumerate(questions):
        selected = payload.answers.get(str(idx))
        if selected is None:
            selected = payload.answers.get(str(q.get("id", "")))
        correct_idx = int(q["correctAnswer"])
        is_correct = selected is not None and int(selected) == correct_idx
        if is_correct:
            correct_count += 1
        else:
            q_topic = q.get("topic") or quiz_row["topic"]
            if q_topic not in weak_topics:
                weak_topics.append(q_topic)

        review.append(
            {
                "id": q.get("id", idx + 1),
                "question": q["question"],
                "options": q["options"],
                "selectedAnswer": selected,
                "correctAnswer": correct_idx,
                "isCorrect": is_correct,
                "explanation": q.get("explanation", ""),
            }
        )

    score_pct = round((correct_count / total_count) * 100) if total_count > 0 else 0
    time_taken = _format_duration(payload.timeTakenSeconds)

    if score_pct >= 80:
        recommendation = f"Strong mastery on {quiz_row['subject']}! Review any missed explanations and try Hard difficulty next."
    elif score_pct >= 50:
        recommendation = f"Good progress on {quiz_row['subject']}. Focus on reviewing {', '.join(weak_topics) or quiz_row['topic']} using flashcards and AI Chat."
    else:
        recommendation = f"Revisit your uploaded {quiz_row['subject']} notes on {', '.join(weak_topics) or quiz_row['topic']} before retaking the quiz."

    attempt_id = f"att-{uuid.uuid4().hex[:12]}"
    now = datetime.now(timezone.utc).isoformat()
    db.execute(
        """
        INSERT INTO quiz_attempts (
            id, quiz_id, user_id, answers_json, score_percentage, correct_count,
            total_count, time_taken, weak_topics_json, recommendation, created_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            attempt_id,
            quiz_row["id"],
            current_user["id"],
            json.dumps(payload.answers),
            score_pct,
            correct_count,
            total_count,
            time_taken,
            json.dumps(weak_topics),
            recommendation,
            now,
        ),
    )

    # Update matching topic mastery progress
    matching_topics = db.execute(
        "SELECT id, progress FROM topics WHERE user_id = ? AND LOWER(subject) = LOWER(?)",
        (current_user["id"], quiz_row["subject"]),
    ).fetchall()
    for t in matching_topics:
        blended = max(int(t["progress"]), min(100, round((int(t["progress"]) + score_pct) / 2)))
        db.execute("UPDATE topics SET progress = ? WHERE id = ?", (blended, t["id"]))

    # Compute overall average quiz score
    avg_row = db.execute(
        "SELECT AVG(score_percentage) AS avg_score FROM quiz_attempts WHERE user_id = ?",
        (current_user["id"],),
    ).fetchone()
    avg_score = f"{round(avg_row['avg_score'])}%" if avg_row and avg_row["avg_score"] is not None else "0%"

    db.execute(
        """
        INSERT INTO notifications (id, user_id, title, message, is_read, created_at)
        VALUES (?, ?, ?, ?, 0, ?)
        """,
        (
            f"notif-{uuid.uuid4().hex[:10]}",
            current_user["id"],
            "Quiz Completed",
            f"You scored {score_pct}% ({correct_count}/{total_count}) on {quiz_row['title']}.",
            now,
        ),
    )

    return {
        "attemptId": attempt_id,
        "scorePercentage": score_pct,
        "correctCount": correct_count,
        "totalCount": total_count,
        "timeTaken": time_taken,
        "weakTopics": weak_topics,
        "recommendation": recommendation,
        "averageQuizScore": avg_score,
        "review": review,
    }


@router.get("/history")
def get_quiz_history(
    current_user: dict = Depends(get_current_user),
    db: sqlite3.Connection = Depends(get_db),
):
    rows = db.execute(
        """
        SELECT qa.*, q.title, q.subject, q.topic, q.difficulty
        FROM quiz_attempts qa
        JOIN quizzes q ON q.id = qa.quiz_id
        WHERE qa.user_id = ?
        ORDER BY qa.created_at DESC
        LIMIT 20
        """,
        (current_user["id"],),
    ).fetchall()

    avg_row = db.execute(
        "SELECT AVG(score_percentage) AS avg_score FROM quiz_attempts WHERE user_id = ?",
        (current_user["id"],),
    ).fetchone()
    avg_score = f"{round(avg_row['avg_score'])}%" if avg_row and avg_row["avg_score"] is not None else "0%"

    return {
        "averageScore": avg_score,
        "attempts": [
            {
                "id": r["id"],
                "quizId": r["quiz_id"],
                "title": r["title"],
                "subject": r["subject"],
                "topic": r["topic"],
                "difficulty": r["difficulty"],
                "scorePercentage": r["score_percentage"],
                "correctCount": r["correct_count"],
                "totalCount": r["total_count"],
                "timeTaken": r["time_taken"],
                "weakTopics": json.loads(r["weak_topics_json"]),
                "createdAt": r["created_at"],
            }
            for r in rows
        ],
    }
