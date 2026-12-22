"""
Database setup and session management.
"""
import json
import logging
import os
from pathlib import Path

from sqlalchemy import create_engine, insert, update
from sqlalchemy.orm import sessionmaker

from app.models.models import Base, GameSave, StoryEntry

# Default to backend/data/dnd_game.db, resolved from this file so the location
# is independent of the process working directory. Override via DATABASE_URL.
_DEFAULT_DB_PATH = Path(__file__).resolve().parent.parent.parent / "data" / "dnd_game.db"
DATABASE_URL = os.getenv("DATABASE_URL", f"sqlite:///{_DEFAULT_DB_PATH}")

engine = create_engine(DATABASE_URL, connect_args={"check_same_thread": False})
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


def init_db():
    """Create all tables."""
    if DATABASE_URL == f"sqlite:///{_DEFAULT_DB_PATH}":
        _DEFAULT_DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    Base.metadata.create_all(bind=engine)
    # Old rows and their replacement entries change in the same transaction.
    with SessionLocal.begin() as db:
        for save in db.query(GameSave).filter(GameSave.legacy_story.notin_(["[]", ""])):
            try:
                entries = json.loads(save.legacy_story)
                if not isinstance(entries, list) or not all(isinstance(e, dict) for e in entries):
                    raise ValueError
            except ValueError:
                logging.error("Skipping malformed legacy story for game %s", save.id)
                continue
            claimed = db.execute(
                update(GameSave)
                .where(GameSave.id == save.id, GameSave.legacy_story == save.legacy_story)
                .values(legacy_story="[]", updated_at=GameSave.updated_at)
            )
            if claimed.rowcount and entries:
                db.execute(insert(StoryEntry), [
                    dict(game_id=save.id, **StoryEntry.values(entry)) for entry in entries
                ])


def get_db():
    """FastAPI dependency for DB sessions."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def get_session_factory():
    """FastAPI dependency returning the session factory (a callable).

    Used for routes that need to open their own sessions across request
    lifetimes — notably streaming endpoints where the DB write happens inside
    an async generator after the response has started. Returns
    ``SessionLocal`` by default; tests override this to point at the test DB.
    """
    return SessionLocal
