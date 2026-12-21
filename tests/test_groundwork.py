"""Migrations runner and config switches."""

import pytest
from sqlalchemy import create_engine, text

from backend import migrations
from backend.migrations import add_column, column_exists, run_migrations, schema_version


def _engine(path):
    engine = create_engine(f"sqlite:///{path.as_posix()}")
    with engine.begin() as conn:
        conn.execute(text("CREATE TABLE jobs (id INTEGER PRIMARY KEY)"))
    return engine


def test_migrations_apply_once_in_order(tmp_db_path):
    engine = _engine(tmp_db_path)
    steps = [
        lambda conn: add_column(conn, "jobs", "source", "TEXT DEFAULT ''"),
        lambda conn: add_column(conn, "jobs", "ats_id", "TEXT DEFAULT ''"),
    ]
    assert run_migrations(engine, steps) == 2
    assert run_migrations(engine, steps) == 2  # second run is a no-op
    with engine.connect() as conn:
        assert column_exists(conn, "jobs", "source")
        assert column_exists(conn, "jobs", "ats_id")


def test_add_column_is_idempotent(tmp_db_path):
    engine = _engine(tmp_db_path)
    with engine.begin() as conn:
        add_column(conn, "jobs", "source", "TEXT")
        add_column(conn, "jobs", "source", "TEXT")
        assert column_exists(conn, "jobs", "source")


def test_newer_database_is_rejected(tmp_db_path):
    engine = _engine(tmp_db_path)
    with engine.begin() as conn:
        conn.execute(text("PRAGMA user_version = 5"))
    with pytest.raises(RuntimeError, match="newer than this code"):
        run_migrations(engine, [])


def test_app_database_is_at_current_version(client):
    from backend.db import engine

    with engine.connect() as conn:
        assert schema_version(conn) == len(migrations.MIGRATIONS)


def test_playwright_tier_skipped_when_disabled(monkeypatch):
    from backend import config
    from backend.scraper import orchestrator

    monkeypatch.setattr(config, "SCRAPE_PLAYWRIGHT", False)
    monkeypatch.setattr(orchestrator, "_fetch", lambda url: None)

    def fail(url):
        raise AssertionError("Playwright tier ran while disabled")

    monkeypatch.setattr(orchestrator, "fetch_with_playwright", fail)
    result = orchestrator.scrape_job("https://example.invalid/job")
    assert result["partial"] is True
