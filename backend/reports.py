"""Persistence for cost analyses with owner-scoped access."""

from contextlib import closing
from datetime import datetime, timezone
import json

from database import get_db


def init_reports():
    with closing(get_db()) as connection, connection:
        connection.execute("""
            CREATE TABLE IF NOT EXISTS analysis_reports (
                id TEXT PRIMARY KEY,
                owner_id TEXT,
                name TEXT NOT NULL,
                created_at TEXT NOT NULL,
                payload TEXT NOT NULL
            )
        """)
        connection.execute("""
            CREATE INDEX IF NOT EXISTS analysis_reports_owner_created
            ON analysis_reports (owner_id, created_at DESC)
        """)


def save_report(report_id, owner_id, name, payload):
    with closing(get_db()) as connection, connection:
        connection.execute(
            "INSERT INTO analysis_reports VALUES (?, ?, ?, ?, ?)",
            (report_id, owner_id, name, datetime.now(timezone.utc).isoformat(),
             json.dumps(payload, allow_nan=False)),
        )


def read_report(report_id, owner_id):
    with closing(get_db()) as connection:
        row = connection.execute(
            "SELECT payload FROM analysis_reports WHERE id = ? AND (owner_id IS NULL OR owner_id = ?)",
            (report_id, owner_id),
        ).fetchone()
    return json.loads(row["payload"]) if row else None


def list_reports(owner_id):
    with closing(get_db()) as connection:
        rows = connection.execute(
            "SELECT id, name, created_at FROM analysis_reports WHERE owner_id = ? "
            "ORDER BY created_at DESC LIMIT 100",
            (owner_id,),
        ).fetchall()
    return [dict(row) for row in rows]
