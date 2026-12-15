from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, sessionmaker

from app.core.config import settings

connect_args = {"check_same_thread": False} if settings.database_url.startswith("sqlite") else {}

engine = create_engine(settings.database_url, connect_args=connect_args, pool_pre_ping=True)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


class Base(DeclarativeBase):
    pass


def init_db() -> None:
    Base.metadata.create_all(bind=engine)
    _sqlite_migrate()


def _sqlite_migrate() -> None:
    """Lightweight column migration for SQLite dev databases."""
    if not settings.database_url.startswith("sqlite"):
        return
    from sqlalchemy import text

    with engine.connect() as conn:
        columns = [row[1] for row in conn.execute(text("PRAGMA table_info(resumes)"))]
        if "file_path" not in columns:
            conn.execute(text("ALTER TABLE resumes ADD COLUMN file_path VARCHAR(1000)"))
            conn.commit()
        if "experience" not in columns:
            conn.execute(text("ALTER TABLE resumes ADD COLUMN experience JSON"))
            conn.commit()
