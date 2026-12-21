"""SQLAlchemy engine + session setup."""

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker, declarative_base

from backend.config import DB_PATH

DATABASE_URL = f"sqlite:///{DB_PATH.as_posix()}"

engine = create_engine(
    DATABASE_URL,
    connect_args={"check_same_thread": False},
    echo=False,
)
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)
Base = declarative_base()


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def init_db():
    from backend import models  # noqa: F401  (registers models on Base)
    from backend.migrations import run_migrations

    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    Base.metadata.create_all(bind=engine)
    run_migrations(engine)
    # Seed default settings if missing
    with SessionLocal() as s:
        from backend.models import Setting
        if not s.query(Setting).filter_by(key="follow_up_days").first():
            s.add(Setting(key="follow_up_days", value="14"))
            s.commit()
