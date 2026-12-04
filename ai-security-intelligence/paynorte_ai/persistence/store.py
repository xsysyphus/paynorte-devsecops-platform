"""Histórico das análises e trilha de auditoria encadeada por hash, em SQLite.

O conteúdo enviado não é guardado: ficam o hash, os metadados e as evidências citadas, já sem dados sensíveis. O
encadeamento revela alteração ou remoção no meio da trilha. Para também detectar corte no final, ou a troca do arquivo
inteiro, o último hash precisa ser exportado para um local imutável.
"""

import hashlib
import json
import sqlite3
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

_GENESIS = "0" * 64

_SCHEMA = """
CREATE TABLE IF NOT EXISTS analysis (
    id TEXT PRIMARY KEY,
    correlation_id TEXT NOT NULL,
    agent TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('queued', 'running', 'succeeded', 'failed', 'rejected')),
    requested_by TEXT NOT NULL,
    created_at TEXT NOT NULL,
    finished_at TEXT,
    commit_sha TEXT,
    image_digest TEXT,
    input_sha256 TEXT NOT NULL,
    documents TEXT NOT NULL,
    report TEXT,
    error_code TEXT,
    error_detail TEXT,
    model TEXT,
    agent_version TEXT,
    response_id TEXT,
    input_tokens INTEGER NOT NULL DEFAULT 0,
    output_tokens INTEGER NOT NULL DEFAULT 0,
    attempts INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS analysis_recent ON analysis (created_at DESC);
CREATE INDEX IF NOT EXISTS analysis_correlation ON analysis (correlation_id, created_at);

CREATE TABLE IF NOT EXISTS review (
    analysis_id TEXT PRIMARY KEY REFERENCES analysis (id),
    reviewer TEXT NOT NULL,
    decision TEXT NOT NULL CHECK (decision IN ('agree', 'disagree', 'needs-more-evidence')),
    comment TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS audit_event (
    seq INTEGER PRIMARY KEY,
    created_at TEXT NOT NULL,
    actor TEXT NOT NULL,
    action TEXT NOT NULL,
    analysis_id TEXT,
    details TEXT NOT NULL,
    previous_hash TEXT NOT NULL,
    hash TEXT NOT NULL UNIQUE
);
CREATE TRIGGER IF NOT EXISTS audit_no_update BEFORE UPDATE ON audit_event
BEGIN SELECT RAISE(ABORT, 'a trilha de auditoria não pode ser alterada'); END;
CREATE TRIGGER IF NOT EXISTS audit_no_delete BEFORE DELETE ON audit_event
BEGIN SELECT RAISE(ABORT, 'a trilha de auditoria não pode ser apagada'); END;
"""

_UPDATABLE = frozenset(
    {
        "status", "finished_at", "report", "error_code", "error_detail", "model", "agent_version", "response_id",
        "input_tokens", "output_tokens", "attempts",
    }
)  # fmt: skip


def now() -> str:
    return datetime.now(UTC).isoformat(timespec="milliseconds")


class Store:
    def __init__(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._db = sqlite3.connect(path, check_same_thread=False, isolation_level=None, timeout=5)
        self._db.row_factory = sqlite3.Row
        self._db.execute("PRAGMA journal_mode = WAL")
        self._db.execute("PRAGMA synchronous = FULL")
        self._db.execute("PRAGMA foreign_keys = ON")
        self._db.executescript(_SCHEMA)
        # banco criado antes do campo error_detail
        columns = {row["name"] for row in self._db.execute("PRAGMA table_info(analysis)")}
        if "error_detail" not in columns:
            self._db.execute("ALTER TABLE analysis ADD COLUMN error_detail TEXT")

    def close(self) -> None:
        with self._lock:
            self._db.close()

    @contextmanager
    def _transaction(self) -> Iterator[sqlite3.Connection]:
        with self._lock:
            self._db.execute("BEGIN IMMEDIATE")
            try:
                yield self._db
            except BaseException:
                self._db.execute("ROLLBACK")
                raise
            self._db.execute("COMMIT")

    def _query(self, sql: str, params: tuple[Any, ...] = ()) -> list[dict[str, Any]]:
        with self._lock:
            return [dict(row) for row in self._db.execute(sql, params).fetchall()]

    def ping(self) -> bool:
        return bool(self._query("SELECT 1 AS ok"))

    def create_analysis(self, record: dict[str, Any]) -> None:
        with self._transaction() as db:
            db.execute(
                """INSERT INTO analysis (id, correlation_id, agent, status, requested_by, created_at, commit_sha,
                                         image_digest, input_sha256, documents)
                   VALUES (:id, :correlation_id, :agent, 'queued', :requested_by, :created_at, :commit_sha,
                           :image_digest, :input_sha256, :documents)""",
                record | {"documents": json.dumps(record["documents"], ensure_ascii=False), "created_at": now()},
            )
            details = {key: record[key] for key in ("agent", "correlation_id", "input_sha256", "commit_sha")}
            _append_event(db, record["requested_by"], "analysis-requested", record["id"], details)

    def update_analysis(self, analysis_id: str, changes: dict[str, Any], action: str, details: dict[str, Any]) -> None:
        if not changes or not changes.keys() <= _UPDATABLE:
            raise ValueError("campo não atualizável")
        assignments = ", ".join(f"{column} = :{column}" for column in changes)
        with self._transaction() as db:
            # os nomes das colunas vêm da lista fixa acima e os valores são sempre parâmetros
            db.execute(f"UPDATE analysis SET {assignments} WHERE id = :id", changes | {"id": analysis_id})  # noqa: S608
            _append_event(db, "system", action, analysis_id, details)

    def fail_interrupted(self) -> int:
        """Marca como falha o que estava em andamento quando o processo parou."""
        pending = self._query("SELECT id FROM analysis WHERE status IN ('queued', 'running')")
        for row in pending:
            changes = {"status": "failed", "error_code": "interrupted", "finished_at": now()}
            self.update_analysis(row["id"], changes, "analysis-failed", {"error_code": "interrupted"})
        return len(pending)

    def get_analysis(self, analysis_id: str) -> dict[str, Any] | None:
        rows = self._query("SELECT * FROM analysis WHERE id = ?", (analysis_id,))
        return self._decode(rows[0]) if rows else None

    def list_analyses(self, limit: int, offset: int, correlation_id: str | None = None) -> list[dict[str, Any]]:
        rows = self._query(
            """SELECT * FROM analysis WHERE (:correlation IS NULL OR correlation_id = :correlation)
               ORDER BY created_at DESC, id LIMIT :limit OFFSET :offset""",
            {"correlation": correlation_id, "limit": limit, "offset": offset},  # type: ignore[arg-type]
        )
        return [self._decode(row) for row in rows]

    def tokens_used_today(self) -> int:
        rows = self._query(
            "SELECT COALESCE(SUM(input_tokens + output_tokens), 0) AS total FROM analysis WHERE created_at >= ?",
            (datetime.now(UTC).date().isoformat(),),
        )
        return int(rows[0]["total"])

    def add_review(self, analysis_id: str, reviewer: str, decision: str, comment: str) -> bool:
        """Registra a única revisão da análise. Devolve ``False`` se ela já tiver sido revisada."""
        with self._transaction() as db:
            cursor = db.execute(
                "INSERT INTO review VALUES (?, ?, ?, ?, ?) ON CONFLICT (analysis_id) DO NOTHING",
                (analysis_id, reviewer, decision, comment, now()),
            )
            if cursor.rowcount != 1:
                return False
            comment_hash = hashlib.sha256(comment.encode()).hexdigest()
            details = {"decision": decision, "comment_sha256": comment_hash}
            _append_event(db, reviewer, "analysis-reviewed", analysis_id, details)
            return True

    def audit_trail(self, after: int, limit: int) -> list[dict[str, Any]]:
        rows = self._query("SELECT * FROM audit_event WHERE seq > ? ORDER BY seq LIMIT ?", (after, limit))
        return [row | {"details": json.loads(row["details"])} for row in rows]

    def verify_audit_trail(self) -> dict[str, Any]:
        previous, count = _GENESIS, 0
        for row in self._query("SELECT * FROM audit_event ORDER BY seq"):
            count += 1
            intact = row["seq"] == count and row["previous_hash"] == previous and row["hash"] == _event_hash(row)
            if not intact:
                return {"valid": False, "events": count, "first_invalid_seq": row["seq"], "head": previous}
            previous = row["hash"]
        return {"valid": True, "events": count, "first_invalid_seq": None, "head": previous}

    def _decode(self, row: dict[str, Any]) -> dict[str, Any]:
        reviews = self._query(
            "SELECT reviewer, decision, comment, created_at FROM review WHERE analysis_id = ?", (row["id"],)
        )
        return row | {
            "documents": json.loads(row["documents"]),
            "report": json.loads(row["report"]) if row["report"] else None,
            "review": reviews[0] if reviews else None,
        }


def _append_event(
    db: sqlite3.Connection, actor: str, action: str, analysis_id: str | None, details: dict[str, Any]
) -> None:
    last = db.execute("SELECT seq, hash FROM audit_event ORDER BY seq DESC LIMIT 1").fetchone()
    event = {
        "seq": last["seq"] + 1 if last else 1,
        "created_at": now(),
        "actor": actor,
        "action": action,
        "analysis_id": analysis_id,
        "details": json.dumps(details, sort_keys=True, ensure_ascii=False),
        "previous_hash": last["hash"] if last else _GENESIS,
    }
    db.execute(
        "INSERT INTO audit_event VALUES (:seq, :created_at, :actor, :action, :analysis_id, :details, "
        ":previous_hash, :hash)",
        event | {"hash": _event_hash(event)},
    )


def _event_hash(event: dict[str, Any]) -> str:
    fields = ("seq", "created_at", "actor", "action", "analysis_id", "details", "previous_hash")
    content = json.dumps([event[name] for name in fields], ensure_ascii=False)
    return hashlib.sha256(content.encode()).hexdigest()
