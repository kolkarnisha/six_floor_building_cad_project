"""SQLAlchemy engine / session.  MySQL first, automatic SQLite fallback for local runs."""
from __future__ import annotations

from loguru import logger
from sqlalchemy import create_engine, text
from sqlalchemy.orm import declarative_base, sessionmaker

from .config import settings

Base = declarative_base()


def _make_engine():
    url = settings.DATABASE_URL
    if url.startswith("sqlite"):
        return create_engine(url, connect_args={"check_same_thread": False}, future=True)
    try:
        eng = create_engine(url, pool_pre_ping=True, pool_recycle=1800, future=True)
        with eng.connect() as conn:
            conn.execute(text("SELECT 1"))
        logger.info("Connected to MySQL at {}:{}/{}", settings.DB_HOST, settings.DB_PORT, settings.DB_NAME)
        return eng
    except Exception as exc:
        if not settings.DB_FALLBACK_SQLITE:
            raise
        logger.warning("MySQL unavailable ({}). Falling back to SQLite at {}", exc.__class__.__name__, settings.SQLITE_PATH)
        return create_engine(settings.SQLITE_URL, connect_args={"check_same_thread": False}, future=True)


engine = _make_engine()
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, future=True)


def init_db() -> None:
    from . import models  # noqa: F401  (register tables)
    Base.metadata.create_all(bind=engine)


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
