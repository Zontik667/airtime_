from datetime import date, datetime, timezone

from sqlalchemy import ForeignKey, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from database import Base


def now() -> datetime:
    return datetime.now(timezone.utc)


def user_fk():
    return mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)


class User(Base):
    __tablename__ = "users"
    id: Mapped[int] = mapped_column(primary_key=True)
    username: Mapped[str] = mapped_column(String(40), unique=True)
    email: Mapped[str] = mapped_column(String(200), unique=True)
    password_hash: Mapped[str] = mapped_column(String(300))


class SessionToken(Base):
    __tablename__ = "sessions"
    token_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[int] = user_fk()
    created_at: Mapped[datetime] = mapped_column(default=now)


class Video(Base):
    __tablename__ = "videos"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = user_fk()
    file_path: Mapped[str] = mapped_column(String(400))
    duration: Mapped[float]
    fps: Mapped[float]
    resolution: Mapped[str] = mapped_column(String(20))


class JumpResult(Base):
    __tablename__ = "jump_results"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = user_fk()
    air_time_ms: Mapped[float]
    estimated_height_cm: Mapped[float]
    takeoff_time: Mapped[float]
    landing_time: Mapped[float]
    video_fps: Mapped[float]
    confidence: Mapped[float | None]          # None = events set by hand
    analysis_type: Mapped[str] = mapped_column(String(10))  # live | video
    created_at: Mapped[datetime] = mapped_column(default=now, index=True)
    video_id: Mapped[int | None] = mapped_column(
        ForeignKey("videos.id", ondelete="SET NULL"))
    source_key: Mapped[str] = mapped_column(String(80), index=True)  # no double save


class TrainingHistory(Base):
    __tablename__ = "training_history"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = user_fk()
    training_date: Mapped[date]
    description: Mapped[str] = mapped_column(Text)
