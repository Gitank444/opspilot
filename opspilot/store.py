"""SQLite persistence. Every state change that must happen once is a conditional UPDATE."""

import json
import sqlite3
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

_SCHEMA = """
CREATE TABLE IF NOT EXISTS incidents (
    id TEXT PRIMARY KEY,
    scenario_key TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'open',
    created_at TEXT NOT NULL,
    fix_applied_at TEXT,
    fix_correct INTEGER
);
CREATE TABLE IF NOT EXISTS investigations (
    id TEXT PRIMARY KEY,
    incident_id TEXT NOT NULL REFERENCES incidents(id),
    provider TEXT NOT NULL,
    model TEXT NOT NULL,
    is_live INTEGER NOT NULL,
    status TEXT NOT NULL DEFAULT 'running',
    created_at TEXT NOT NULL,
    finished_at TEXT,
    result TEXT
);
CREATE UNIQUE INDEX IF NOT EXISTS one_running_investigation
    ON investigations(incident_id) WHERE status = 'running';
CREATE TABLE IF NOT EXISTS events (
    investigation_id TEXT NOT NULL REFERENCES investigations(id),
    seq INTEGER NOT NULL,
    type TEXT NOT NULL,
    payload TEXT NOT NULL,
    created_at TEXT NOT NULL,
    PRIMARY KEY (investigation_id, seq)
);
CREATE TABLE IF NOT EXISTS proposals (
    id TEXT PRIMARY KEY,
    incident_id TEXT NOT NULL REFERENCES incidents(id),
    investigation_id TEXT NOT NULL UNIQUE REFERENCES investigations(id),
    action TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'pending',
    created_at TEXT NOT NULL,
    decided_at TEXT,
    decided_by TEXT,
    note TEXT
);
CREATE TABLE IF NOT EXISTS audit_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    created_at TEXT NOT NULL,
    actor TEXT NOT NULL,
    event TEXT NOT NULL,
    incident_id TEXT,
    investigation_id TEXT,
    detail TEXT NOT NULL
);
"""

Row = dict[str, Any]


class ConflictError(Exception):
    """The requested change is not allowed in the current state."""


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="milliseconds")


def _new_id(prefix: str) -> str:
    return f"{prefix}-{uuid.uuid4().hex[:8]}"


class Store:
    def __init__(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        self._path = path
        with self._connect() as db:
            db.execute("PRAGMA journal_mode=WAL")
            db.executescript(_SCHEMA)

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        """One short-lived connection per operation, committed on success."""
        connection = sqlite3.connect(self._path, timeout=10)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys=ON")
        try:
            with connection:
                yield connection
        finally:
            connection.close()

    def _one(self, sql: str, *params: object) -> Row | None:
        with self._connect() as db:
            row = db.execute(sql, params).fetchone()
        return dict(row) if row else None

    def _all(self, sql: str, *params: object) -> list[Row]:
        with self._connect() as db:
            return [dict(row) for row in db.execute(sql, params).fetchall()]

    # --- incidents ------------------------------------------------------------------------

    def create_incident(self, scenario_key: str) -> str:
        incident_id = _new_id("INC")
        with self._connect() as db:
            db.execute("BEGIN IMMEDIATE")
            # Only one system is simulated, so a new incident replaces an unresolved one.
            busy = db.execute("SELECT 1 FROM investigations WHERE status = 'running'").fetchone()
            if busy:
                raise ConflictError("An investigation is running. Stop it first.")
            db.execute("UPDATE incidents SET status = 'closed' WHERE status = 'open'")
            db.execute("UPDATE proposals SET status = 'expired' WHERE status = 'pending'")
            db.execute(
                "INSERT INTO incidents (id, scenario_key, created_at) VALUES (?, ?, ?)",
                (incident_id, scenario_key, _now()),
            )
        return incident_id

    def incident(self, incident_id: str) -> Row | None:
        return self._one("SELECT * FROM incidents WHERE id = ?", incident_id)

    def latest_incident(self) -> Row | None:
        return self._one("SELECT * FROM incidents ORDER BY rowid DESC LIMIT 1")

    # --- investigations -------------------------------------------------------------------

    def create_investigation(
        self, incident_id: str, provider: str, model: str, is_live: bool
    ) -> str:
        investigation_id = _new_id("INV")
        with self._connect() as db:
            db.execute("BEGIN IMMEDIATE")
            incident = db.execute(
                "SELECT status FROM incidents WHERE id = ?", (incident_id,)
            ).fetchone()
            if incident is None or incident["status"] != "open":
                raise ConflictError("Only an open incident can be investigated.")
            try:
                db.execute(
                    "INSERT INTO investigations (id, incident_id, provider, model, is_live, "
                    "created_at) VALUES (?, ?, ?, ?, ?, ?)",
                    (investigation_id, incident_id, provider, model, is_live, _now()),
                )
            except sqlite3.IntegrityError as exc:
                raise ConflictError("This incident is already being investigated.") from exc
            db.execute(
                "UPDATE proposals SET status = 'expired' WHERE incident_id = ? "
                "AND status = 'pending'",
                (incident_id,),
            )
        return investigation_id

    def finish_investigation(
        self, investigation_id: str, status: str, result: Row, action: Row | None
    ) -> None:
        """Store the result and, for a completed run, the proposal in one transaction."""
        with self._connect() as db:
            row = db.execute(
                "UPDATE investigations SET status = ?, finished_at = ?, result = ? "
                "WHERE id = ? AND status = 'running' RETURNING incident_id",
                (status, _now(), json.dumps(result), investigation_id),
            ).fetchone()
            if row and action:
                db.execute(
                    "INSERT INTO proposals (id, incident_id, investigation_id, action, created_at) "
                    "VALUES (?, ?, ?, ?, ?)",
                    (
                        _new_id("FIX"),
                        row["incident_id"],
                        investigation_id,
                        json.dumps(action),
                        _now(),
                    ),
                )

    def investigation(self, investigation_id: str) -> Row | None:
        return _decode(
            self._one("SELECT * FROM investigations WHERE id = ?", investigation_id), "result"
        )

    def investigations(self, incident_id: str) -> list[Row]:
        return self._all(
            "SELECT id, provider, model, is_live, status, created_at, finished_at "
            "FROM investigations WHERE incident_id = ? ORDER BY rowid DESC",
            incident_id,
        )

    def interrupt_running(self) -> int:
        """Called at startup: threads of a previous process no longer exist."""
        with self._connect() as db:
            return db.execute(
                "UPDATE investigations SET status = 'interrupted', finished_at = ? "
                "WHERE status = 'running'",
                (_now(),),
            ).rowcount

    # --- events ---------------------------------------------------------------------------

    def add_event(self, investigation_id: str, event_type: str, payload: Row) -> None:
        with self._connect() as db:
            db.execute(
                "INSERT INTO events (investigation_id, seq, type, payload, created_at) SELECT ?, "
                "COALESCE(MAX(seq), 0) + 1, ?, ?, ? FROM events WHERE investigation_id = ?",
                (investigation_id, event_type, json.dumps(payload), _now(), investigation_id),
            )

    def events(self, investigation_id: str, after: int = 0) -> list[Row]:
        rows = self._all(
            "SELECT seq, type, payload, created_at FROM events "
            "WHERE investigation_id = ? AND seq > ? ORDER BY seq",
            investigation_id,
            after,
        )
        return [{**row, "payload": json.loads(row["payload"])} for row in rows]

    # --- proposals ------------------------------------------------------------------------

    def proposal(self, proposal_id: str) -> Row | None:
        return _decode(self._one("SELECT * FROM proposals WHERE id = ?", proposal_id), "action")

    def proposal_for(self, investigation_id: str) -> Row | None:
        return _decode(
            self._one("SELECT * FROM proposals WHERE investigation_id = ?", investigation_id),
            "action",
        )

    def reject(self, proposal_id: str, actor: str, note: str) -> None:
        with self._connect() as db:
            changed = db.execute(
                "UPDATE proposals SET status = 'rejected', decided_at = ?, decided_by = ?, "
                "note = ? "
                "WHERE id = ? AND status = 'pending'",
                (_now(), actor, note, proposal_id),
            ).rowcount
        if not changed:
            raise ConflictError("This proposal is no longer waiting for a decision.")

    def approve_and_apply(self, proposal_id: str, actor: str, note: str, correct: bool) -> None:
        """Approve and apply in one transaction, so a fix can never run twice."""
        with self._connect() as db:
            row = db.execute(
                "UPDATE proposals SET status = 'approved', decided_at = ?, decided_by = ?, "
                "note = ? "
                "WHERE id = ? AND status = 'pending' AND incident_id IN "
                "(SELECT id FROM incidents WHERE status = 'open') RETURNING incident_id",
                (_now(), actor, note, proposal_id),
            ).fetchone()
            if row is None:
                raise ConflictError("This proposal is no longer waiting for a decision.")
            db.execute(
                "UPDATE incidents SET fix_applied_at = ?, fix_correct = ?, status = ? WHERE id = ?",
                (_now(), correct, "resolved" if correct else "open", row["incident_id"]),
            )

    # --- audit ----------------------------------------------------------------------------

    def audit(
        self,
        actor: str,
        event: str,
        detail: Row,
        incident_id: str | None = None,
        investigation_id: str | None = None,
    ) -> None:
        with self._connect() as db:
            db.execute(
                "INSERT INTO audit_log (created_at, actor, event, incident_id, investigation_id, "
                "detail) VALUES (?, ?, ?, ?, ?, ?)",
                (_now(), actor, event, incident_id, investigation_id, json.dumps(detail)),
            )

    def audit_entries(self, incident_id: str | None = None, limit: int = 500) -> list[Row]:
        rows = self._all(
            "SELECT * FROM audit_log WHERE (?1 IS NULL OR incident_id = ?1) "
            "ORDER BY id DESC LIMIT ?2",
            incident_id,
            limit,
        )
        return [{**row, "detail": json.loads(row["detail"])} for row in rows]


def _decode(row: Row | None, column: str) -> Row | None:
    if row is not None and row[column] is not None:
        row[column] = json.loads(row[column])
    return row
