import os
from pathlib import Path

from sqlalchemy import create_engine, event
from sqlalchemy.orm import DeclarativeBase, sessionmaker

DATA_DIR = Path(os.getenv("DATA_DIR", Path(__file__).parent / "data"))
VIDEO_DIR = DATA_DIR / "videos"
TMP_DIR = DATA_DIR / "tmp"
for d in (VIDEO_DIR, TMP_DIR):
    d.mkdir(parents=True, exist_ok=True)

# For PostgreSQL set DATABASE_URL=postgresql+psycopg://user:pass@host/db
DATABASE_URL = os.getenv("DATABASE_URL", f"sqlite:///{DATA_DIR / 'airtime.db'}")
_sqlite = DATABASE_URL.startswith("sqlite")
engine = create_engine(DATABASE_URL,
                       connect_args={"check_same_thread": False} if _sqlite else {})

if _sqlite:
    @event.listens_for(engine, "connect")
    def _fk(conn, _):
        conn.execute("PRAGMA foreign_keys=ON")

SessionLocal = sessionmaker(engine, expire_on_commit=False)


class Base(DeclarativeBase):
    pass


def init_db():
    import models  # noqa: F401
    Base.metadata.create_all(engine)


def get_db():
    with SessionLocal() as db:
        yield db
