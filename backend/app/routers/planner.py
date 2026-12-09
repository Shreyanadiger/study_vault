from datetime import datetime, timezone
import json
import sqlite3
import uuid
from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field

from ..database import get_db
from ..security import get_current_user
from ..services.ai_service import generate_study_plan_data
from .documents import serialize_topic

router = APIRouter(prefix="/planner", tags=["Study Planner"])


class GeneratePlanRequest(BaseModel):
    examDate: str
    dailyHours: float = Field(default=3.0, ge=0.5, le=16.0)
    preference: str = "Balanced"


class ToggleDayRequest(BaseModel):
    completed: bool


def _serialize_plan(row: sqlite3.Row | None) -> dict:
    if row is None:
        return {
            "id": None,
            "title": "Your Study Schedule",
            "examDate": "",
            "dailyHours": 3.0,
            "preference": "Balanced",
            "totalHours": 0,
            "days": [],
        }
    return {
        "id": row["id"],
        "title": row["title"],
        "examDate": row["exam_date"],
        "dailyHours": row["daily_hours"],
        "preference": row["preference"],
        "totalHours": row["total_hours"],
        "days": json.loads(row["days_json"]),
        "createdAt": row["created_at"],
    }


@router.get("")
def get_latest_plan(
    current_user: dict = Depends(get_current_user),
    db: sqlite3.Connection = Depends(get_db),
):
    row = db.execute(
        "SELECT * FROM study_plans WHERE user_id = ? ORDER BY created_at DESC LIMIT 1",
        (current_user["id"],),
    ).fetchone()
    return {"studyPlan": _serialize_plan(row)}


@router.post("/generate", status_code=status.HTTP_201_CREATED)
def generate_plan(
    payload: GeneratePlanRequest,
    current_user: dict = Depends(get_current_user),
    db: sqlite3.Connection = Depends(get_db),
):
    topic_rows = db.execute(
        "SELECT * FROM topics WHERE user_id = ? ORDER BY created_at DESC",
        (current_user["id"],),
    ).fetchall()
    topics = [serialize_topic(t) for t in topic_rows]

    generated = generate_study_plan_data(
        exam_date_str=payload.examDate,
        daily_hours=payload.dailyHours,
        preference=payload.preference,
        topics=topics,
    )

    plan_id = f"plan-{uuid.uuid4().hex[:12]}"
    now = datetime.now(timezone.utc).isoformat()
    db.execute(
        """
        INSERT INTO study_plans (
            id, user_id, title, exam_date, daily_hours, preference, total_hours, days_json, created_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            plan_id,
            current_user["id"],
            generated["title"],
            payload.examDate,
            payload.dailyHours,
            payload.preference,
            generated["totalHours"],
            json.dumps(generated["days"]),
            now,
        ),
    )

    row = db.execute("SELECT * FROM study_plans WHERE id = ?", (plan_id,)).fetchone()
    return {"studyPlan": _serialize_plan(row)}


@router.patch("/days/{day_number}")
def toggle_day_completion(
    day_number: int,
    payload: ToggleDayRequest,
    current_user: dict = Depends(get_current_user),
    db: sqlite3.Connection = Depends(get_db),
):
    row = db.execute(
        "SELECT * FROM study_plans WHERE user_id = ? ORDER BY created_at DESC LIMIT 1",
        (current_user["id"],),
    ).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="No active study plan found")

    days = json.loads(row["days_json"])
    found = False
    for d in days:
        if d.get("dayNumber") == day_number:
            d["completed"] = payload.completed
            found = True
            break
    if not found:
        raise HTTPException(status_code=404, detail=f"Day {day_number} not found in schedule")

    db.execute(
        "UPDATE study_plans SET days_json = ? WHERE id = ?",
        (json.dumps(days), row["id"]),
    )
    updated = db.execute("SELECT * FROM study_plans WHERE id = ?", (row["id"],)).fetchone()
    return {"studyPlan": _serialize_plan(updated)}
