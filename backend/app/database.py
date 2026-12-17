from collections.abc import Generator

from sqlalchemy import create_engine, text
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.config import DATABASE_URL, ensure_storage_dirs


class Base(DeclarativeBase):
    """Base ORM class for SQLAlchemy models."""


connect_args = {"check_same_thread": False} if DATABASE_URL.startswith("sqlite") else {}
engine = create_engine(DATABASE_URL, connect_args=connect_args)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


def get_db() -> Generator[Session, None, None]:
    """Yield a scoped database session."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def _migrate_sqlite_columns() -> None:
    """Safely add new columns to existing SQLite tables without losing saved projects."""
    if not DATABASE_URL.startswith("sqlite"):
        return
    expected_columns = {
        "design_variants_json": "TEXT",
        "active_variant_id": "VARCHAR(64)",
        "rate_overrides_json": "TEXT",
        "is_ai_image_generated": "BOOLEAN NOT NULL DEFAULT 0",
        "ai_limitation_reason": "TEXT",
        "architectural_plan": "TEXT",
    }
    with engine.begin() as conn:
        rows = conn.execute(text("PRAGMA table_info(projects)")).fetchall()
        existing = {row[1] for row in rows}
        for col_name, col_type in expected_columns.items():
            if col_name not in existing:
                conn.execute(text(f"ALTER TABLE projects ADD COLUMN {col_name} {col_type}"))


def init_db() -> None:
    """Create storage directories, database tables, and run lightweight migrations."""
    ensure_storage_dirs()
    import app.models  # noqa: F401

    Base.metadata.create_all(bind=engine)
    _migrate_sqlite_columns()
