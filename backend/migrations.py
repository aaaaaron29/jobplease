"""SQLite schema migrations.

`Base.metadata.create_all` creates missing tables but never alters existing
ones, so column changes to existing tables go here.

- Each entry in MIGRATIONS runs once, in order. The number applied is stored in
  SQLite's `PRAGMA user_version`.
- Every migration must be idempotent: on a new database, `create_all` has
  already built the latest schema before migrations run.
- Append new migrations to the end. Never reorder or remove entries.
"""

from typing import Callable

from sqlalchemy import text
from sqlalchemy.engine import Connection, Engine

Migration = Callable[[Connection], None]


def column_exists(conn: Connection, table: str, column: str) -> bool:
    rows = conn.execute(text(f'PRAGMA table_info("{table}")')).fetchall()
    return any(row[1] == column for row in rows)


def add_column(conn: Connection, table: str, column: str, ddl: str) -> None:
    """Add a column if it's missing. `ddl` is the type and constraints, e.g. "TEXT DEFAULT ''"."""
    if not column_exists(conn, table, column):
        conn.execute(text(f'ALTER TABLE "{table}" ADD COLUMN "{column}" {ddl}'))


# Example entry: lambda conn: add_column(conn, "jobs", "source", "TEXT DEFAULT ''")
MIGRATIONS: list[Migration] = [
    # 1 — plan step 1.4: link status changes to the email that caused them.
    lambda conn: add_column(
        conn, "status_history", "email_event_id",
        "INTEGER REFERENCES email_events(id) ON DELETE SET NULL",
    ),
    # 2 — plan step 1.6: job reference IDs and job source tags.
    lambda conn: (
        add_column(conn, "jobs", "ref_ids", "TEXT DEFAULT ''"),
        add_column(conn, "jobs", "source", "TEXT DEFAULT ''"),
        add_column(conn, "email_events", "ref_ids", "TEXT DEFAULT ''"),
    ),
    # 3 — date_applied from emails was the UTC day; use the APP_TIMEZONE day.
    lambda conn: fix_email_dates_to_local(conn),
    # 4 — new "Assessment" status: move Applied jobs that already got an assessment email.
    lambda conn: promote_assessed_jobs(conn),
    # 5 — company-name cleanup: remember the replaced name so undo can restore it.
    lambda conn: add_column(conn, "email_events", "prev_company", "TEXT DEFAULT ''"),
    # 6 — Upcoming: the due date or appointment an email states (the deadlines table is new,
    # so create_all builds it).
    lambda conn: (
        add_column(conn, "email_events", "due_at", "DATETIME"),
        add_column(conn, "email_events", "due_has_time", "BOOLEAN DEFAULT 0"),
        add_column(conn, "email_events", "due_kind", "TEXT DEFAULT ''"),
    ),
    # 7 — Upcoming items with no date ("do this soon").
    lambda conn: add_column(conn, "deadlines", "undated", "BOOLEAN DEFAULT 0"),
    # 8 — H-1B: an employer picked by hand for the job (the h1b_employers table is new).
    lambda conn: add_column(conn, "jobs", "h1b_name", "TEXT DEFAULT ''"),
]


def promote_assessed_jobs(conn: Connection) -> None:
    """Assessment emails used to leave a job at Applied. Move those jobs to Assessment.

    The status change is recorded against the email (as if it had been applied after this
    change), so undoing that email in the Inbox returns the job to Applied.
    """
    from datetime import datetime, timezone

    if not column_exists(conn, "status_history", "email_event_id"):
        return
    rows = conn.execute(text(
        "SELECT e.id, j.id FROM email_events e JOIN jobs j ON j.id = e.job_id "
        "WHERE e.state = 'applied' AND e.event_type = 'assessment' AND j.status = 'Applied' "
        "ORDER BY e.received_at"
    )).fetchall()
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    done: set[int] = set()
    for event_id, job_id in rows:
        if job_id in done:
            continue
        done.add(job_id)
        conn.execute(text("UPDATE jobs SET status = 'Assessment', status_changed_at = :now WHERE id = :id"),
                     {"now": now, "id": job_id})
        conn.execute(text("INSERT INTO status_history (job_id, status, changed_at, email_event_id) "
                          "VALUES (:job, 'Assessment', :now, :event)"), {"job": job_id, "now": now, "event": event_id})
        conn.execute(text("UPDATE email_events SET proposed_status = 'Assessment', proposed_action = 'update', "
                          "prev_status = 'Applied' WHERE id = :id"), {"id": event_id})


def fix_email_dates_to_local(conn: Connection) -> None:
    """Re-date jobs whose date_applied the app set from an email's UTC timestamp.

    Only touches a job when its date_applied equals the UTC day of the email that
    created it (or moved it out of Saved), so dates typed by hand are left alone.
    """
    from datetime import datetime

    from backend import timeutil

    if not column_exists(conn, "email_events", "created_job"):
        return
    rows = conn.execute(text(
        "SELECT j.id, j.date_applied, e.received_at FROM jobs j "
        "JOIN email_events e ON e.job_id = j.id "
        "WHERE e.state = 'applied' AND (e.created_job = 1 OR e.prev_status = 'Saved') "
        "AND j.date_applied != ''"
    )).fetchall()
    for job_id, date_applied, received in rows:
        received = received if isinstance(received, datetime) else datetime.fromisoformat(str(received))
        utc_day, local_day = received.date().isoformat(), timeutil.local_date(received).isoformat()
        if date_applied == utc_day and utc_day != local_day:
            conn.execute(text("UPDATE jobs SET date_applied = :d WHERE id = :id"), {"d": local_day, "id": job_id})


def schema_version(conn: Connection) -> int:
    return conn.execute(text("PRAGMA user_version")).scalar_one()


def run_migrations(engine: Engine, migrations: list[Migration] | None = None) -> int:
    """Apply pending migrations. Returns the resulting schema version."""
    migrations = MIGRATIONS if migrations is None else migrations
    with engine.begin() as conn:
        version = schema_version(conn)
        if version > len(migrations):
            raise RuntimeError(
                f"Database schema version {version} is newer than this code "
                f"({len(migrations)}). Update the code before using this database."
            )
        for number, migration in enumerate(migrations[version:], start=version + 1):
            migration(conn)
            conn.execute(text(f"PRAGMA user_version = {number}"))
        return schema_version(conn)
