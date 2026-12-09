from datetime import datetime, timezone
import sqlite3
import uuid
from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field

from ..database import get_db
from ..security import (
    create_access_token,
    get_current_user,
    hash_password,
    serialize_user,
    verify_password,
)

router = APIRouter(prefix="/auth", tags=["Authentication"])


class RegisterRequest(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    email: str = Field(min_length=3, max_length=255)
    password: str = Field(min_length=4, max_length=128)


class LoginRequest(BaseModel):
    email: str = Field(min_length=3, max_length=255)
    password: str = Field(min_length=1, max_length=128)


class ProfileUpdateRequest(BaseModel):
    name: str | None = None
    email: str | None = None
    course: str | None = None
    year: str | None = None
    dailyGoalHours: float | None = None
    difficultyPreference: str | None = None
    aiResponseStyle: str | None = None
    showSourcesToggle: bool | None = None
    notificationsEnabled: bool | None = None


@router.post("/register", status_code=status.HTTP_201_CREATED)
def register(payload: RegisterRequest, db: sqlite3.Connection = Depends(get_db)):
    email = payload.email.strip().lower()
    existing = db.execute("SELECT id FROM users WHERE email = ?", (email,)).fetchone()
    if existing is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An account with this email already exists. Please sign in.",
        )

    user_id = f"user-{uuid.uuid4().hex[:12]}"
    now = datetime.now(timezone.utc).isoformat()
    db.execute(
        """
        INSERT INTO users (id, name, email, password_hash, created_at)
        VALUES (?, ?, ?, ?, ?)
        """,
        (user_id, payload.name.strip(), email, hash_password(payload.password), now),
    )

    notif_id = f"notif-{uuid.uuid4().hex[:10]}"
    db.execute(
        """
        INSERT INTO notifications (id, user_id, title, message, is_read, created_at)
        VALUES (?, ?, ?, ?, 0, ?)
        """,
        (
            notif_id,
            user_id,
            "Welcome to StudyVault AI",
            "Upload your first PDF, DOCX, PPTX, or TXT file to start asking AI questions and generating quizzes.",
            now,
        ),
    )

    row = db.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
    token = create_access_token(user_id, email)
    return {"token": token, "user": serialize_user(row)}


@router.post("/login")
def login(payload: LoginRequest, db: sqlite3.Connection = Depends(get_db)):
    email = payload.email.strip().lower()
    row = db.execute("SELECT * FROM users WHERE email = ?", (email,)).fetchone()
    if row is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="No account found for this email. Click 'Register Now' below to create one.",
        )
    if not verify_password(payload.password, row["password_hash"]):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Incorrect password. Please try again.",
        )

    token = create_access_token(row["id"], row["email"])
    return {"token": token, "user": serialize_user(row)}


@router.post("/demo")
def demo_login(db: sqlite3.Connection = Depends(get_db)):
    email = "shreya@university.edu"
    row = db.execute("SELECT * FROM users WHERE email = ?", (email,)).fetchone()
    if row is None:
        user_id = f"user-{uuid.uuid4().hex[:12]}"
        now = datetime.now(timezone.utc).isoformat()
        db.execute(
            """
            INSERT INTO users (id, name, email, password_hash, created_at)
            VALUES (?, ?, ?, ?, ?)
            """,
            (user_id, "Shreya", email, hash_password("studyvault-demo"), now),
        )
        db.execute(
            """
            INSERT INTO notifications (id, user_id, title, message, is_read, created_at)
            VALUES (?, ?, ?, ?, 0, ?)
            """,
            (
                f"notif-{uuid.uuid4().hex[:10]}",
                user_id,
                "Welcome to StudyVault AI",
                "Upload your first PDF, DOCX, PPTX, or TXT file to start asking AI questions and generating quizzes.",
                now,
            ),
        )
        row = db.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()

    token = create_access_token(row["id"], row["email"])
    return {"token": token, "user": serialize_user(row)}


@router.get("/me")
def get_me(current_user: dict = Depends(get_current_user)):
    return {"user": current_user}


@router.put("/profile")
def update_profile(
    payload: ProfileUpdateRequest,
    current_user: dict = Depends(get_current_user),
    db: sqlite3.Connection = Depends(get_db),
):
    row = db.execute("SELECT * FROM users WHERE id = ?", (current_user["id"],)).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="User not found")

    new_email = (payload.email or row["email"]).strip().lower()
    if new_email != row["email"]:
        conflict = db.execute(
            "SELECT id FROM users WHERE email = ? AND id != ?",
            (new_email, current_user["id"]),
        ).fetchone()
        if conflict:
            raise HTTPException(status_code=409, detail="Email is already in use.")

    db.execute(
        """
        UPDATE users
        SET name = ?,
            email = ?,
            course = ?,
            year = ?,
            daily_goal_hours = ?,
            difficulty_preference = ?,
            ai_response_style = ?,
            show_sources_toggle = ?,
            notifications_enabled = ?
        WHERE id = ?
        """,
        (
            (payload.name if payload.name is not None else row["name"]).strip(),
            new_email,
            payload.course if payload.course is not None else row["course"],
            payload.year if payload.year is not None else row["year"],
            payload.dailyGoalHours if payload.dailyGoalHours is not None else row["daily_goal_hours"],
            payload.difficultyPreference if payload.difficultyPreference is not None else row["difficulty_preference"],
            payload.aiResponseStyle if payload.aiResponseStyle is not None else row["ai_response_style"],
            int(payload.showSourcesToggle) if payload.showSourcesToggle is not None else row["show_sources_toggle"],
            int(payload.notificationsEnabled) if payload.notificationsEnabled is not None else row["notifications_enabled"],
            current_user["id"],
        ),
    )

    updated = db.execute("SELECT * FROM users WHERE id = ?", (current_user["id"],)).fetchone()
    return {"user": serialize_user(updated)}
