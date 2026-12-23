"""SQLite persistence for the lightweight annotation app."""

from __future__ import annotations

import json
import secrets
import sqlite3
import threading
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

ROLE_ORDER = ("annotator_a", "annotator_b", "reviewer", "adjudicated")
TOKEN_ROLES = ("annotator_a", "annotator_b", "reviewer")


def _now() -> str:
    return datetime.now(UTC).isoformat()


class AnnotationStore:
    def __init__(self, db_path: Path) -> None:
        self.db_path = Path(db_path).resolve()
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._init_schema()

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(str(self.db_path), timeout=15)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA busy_timeout = 15000")
        connection.execute("PRAGMA foreign_keys = ON")
        return connection

    def _init_schema(self) -> None:
        with self._connect() as connection:
            connection.execute("PRAGMA journal_mode = WAL")
            connection.executescript(
                """
                CREATE TABLE IF NOT EXISTS meta (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS judgments (
                    owner_role TEXT NOT NULL,
                    query_id TEXT NOT NULL,
                    document_id TEXT NOT NULL,
                    evidence_group_id TEXT NOT NULL,
                    relevance_grade INTEGER NOT NULL,
                    decision_polarity TEXT NOT NULL,
                    relation_type TEXT NOT NULL,
                    joint_support INTEGER NOT NULL DEFAULT 0,
                    spans_json TEXT NOT NULL,
                    negative_reason TEXT,
                    annotation_note TEXT NOT NULL DEFAULT '',
                    judgment_status TEXT NOT NULL,
                    annotation_version TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    PRIMARY KEY (owner_role, query_id, document_id, evidence_group_id)
                );
                CREATE TABLE IF NOT EXISTS pool_reviews (
                    owner_role TEXT NOT NULL,
                    query_id TEXT NOT NULL,
                    pool_status TEXT NOT NULL,
                    checked_all_documents INTEGER NOT NULL DEFAULT 0,
                    note TEXT NOT NULL DEFAULT '',
                    updated_at TEXT NOT NULL,
                    PRIMARY KEY (owner_role, query_id)
                );
                """
            )

    # ------------------------------------------------------------------- meta
    def get_meta(self, key: str) -> str | None:
        with self._connect() as connection:
            row = connection.execute(
                "SELECT value FROM meta WHERE key = ?", (key,)
            ).fetchone()
            return row["value"] if row else None

    def set_meta(self, key: str, value: str) -> None:
        with self._lock, self._connect() as connection:
            connection.execute(
                "INSERT INTO meta (key, value) VALUES (?, ?) "
                "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                (key, value),
            )

    def resolve_tokens(self, env_tokens: dict[str, str] | None = None) -> dict[str, str]:
        resolved: dict[str, str] = {}
        for role in TOKEN_ROLES:
            env_value = (env_tokens or {}).get(role, "").strip()
            if env_value:
                token = env_value
            else:
                token = self.get_meta(f"token_{role}") or ""
            if not token:
                token = secrets.token_urlsafe(6)
            self.set_meta(f"token_{role}", token)
            resolved[role] = token
        return resolved

    # --------------------------------------------------------------- helpers
    def _row_to_judgment(self, row: sqlite3.Row) -> dict[str, Any]:
        return {
            "owner_role": row["owner_role"],
            "query_id": row["query_id"],
            "document_id": row["document_id"],
            "evidence_group_id": row["evidence_group_id"],
            "relevance_grade": row["relevance_grade"],
            "decision_polarity": row["decision_polarity"],
            "relation_type": row["relation_type"],
            "joint_support": bool(row["joint_support"]),
            "spans": json.loads(row["spans_json"]),
            "negative_reason": row["negative_reason"],
            "annotation_note": row["annotation_note"],
            "judgment_status": row["judgment_status"],
            "annotation_version": row["annotation_version"],
            "updated_at": row["updated_at"],
        }

    def _row_to_pool_review(self, row: sqlite3.Row) -> dict[str, Any]:
        return {
            "owner_role": row["owner_role"],
            "query_id": row["query_id"],
            "pool_status": row["pool_status"],
            "checked_all_documents": bool(row["checked_all_documents"]),
            "note": row["note"],
            "updated_at": row["updated_at"],
        }

    # ------------------------------------------------------------- judgments
    def list_judgments(
        self, owner_role: str | None = None, query_id: str | None = None
    ) -> list[dict[str, Any]]:
        clauses = []
        params: list[Any] = []
        if owner_role is not None:
            clauses.append("owner_role = ?")
            params.append(owner_role)
        if query_id is not None:
            clauses.append("query_id = ?")
            params.append(query_id)
        where = (" WHERE " + " AND ".join(clauses)) if clauses else ""
        sql = (
            "SELECT * FROM judgments"
            + where
            + " ORDER BY query_id, document_id, evidence_group_id"
        )
        with self._connect() as connection:
            rows = connection.execute(sql, params).fetchall()
            return [self._row_to_judgment(row) for row in rows]

    def next_group_id(self, owner_role: str, query_id: str, document_id: str) -> str:
        existing = {
            row["evidence_group_id"]
            for row in self.list_judgments(owner_role=owner_role, query_id=query_id)
            if row["document_id"] == document_id
        }
        index = 1
        while True:
            candidate = f"eg_{query_id}_{document_id}_{index}"
            if candidate not in existing:
                return candidate
            index += 1

    def upsert_judgment(
        self,
        record: dict[str, Any],
        *,
        owner_role: str,
        judgment_status: str,
        annotation_version: str,
    ) -> dict[str, Any]:
        now = _now()
        with self._lock, self._connect() as connection:
            connection.execute(
                """
                INSERT INTO judgments (
                    owner_role, query_id, document_id, evidence_group_id,
                    relevance_grade, decision_polarity, relation_type, joint_support,
                    spans_json, negative_reason, annotation_note, judgment_status,
                    annotation_version, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(owner_role, query_id, document_id, evidence_group_id)
                DO UPDATE SET
                    relevance_grade = excluded.relevance_grade,
                    decision_polarity = excluded.decision_polarity,
                    relation_type = excluded.relation_type,
                    joint_support = excluded.joint_support,
                    spans_json = excluded.spans_json,
                    negative_reason = excluded.negative_reason,
                    annotation_note = excluded.annotation_note,
                    judgment_status = excluded.judgment_status,
                    annotation_version = excluded.annotation_version,
                    updated_at = excluded.updated_at
                """,
                (
                    owner_role,
                    record["query_id"],
                    record["document_id"],
                    record["evidence_group_id"],
                    record["relevance_grade"],
                    record["decision_polarity"],
                    record["relation_type"],
                    int(bool(record["joint_support"])),
                    json.dumps(record["spans"], ensure_ascii=False),
                    record["negative_reason"],
                    record["annotation_note"],
                    judgment_status,
                    annotation_version,
                    now,
                ),
            )
        saved = dict(record)
        saved.update(
            {
                "owner_role": owner_role,
                "judgment_status": judgment_status,
                "annotation_version": annotation_version,
                "updated_at": now,
            }
        )
        return saved

    def delete_judgment(
        self,
        *,
        owner_role: str,
        query_id: str,
        document_id: str,
        evidence_group_id: str,
    ) -> bool:
        with self._lock, self._connect() as connection:
            cursor = connection.execute(
                "DELETE FROM judgments WHERE owner_role = ? AND query_id = ? "
                "AND document_id = ? AND evidence_group_id = ?",
                (owner_role, query_id, document_id, evidence_group_id),
            )
            return cursor.rowcount > 0

    def replace_document_judgments(
        self,
        *,
        owner_role: str,
        query_id: str,
        document_id: str,
        records: list[dict[str, Any]],
        judgment_status: str,
        annotation_version: str,
    ) -> list[dict[str, Any]]:
        now = _now()
        with self._lock, self._connect() as connection:
            connection.execute(
                "DELETE FROM judgments WHERE owner_role = ? AND query_id = ? "
                "AND document_id = ?",
                (owner_role, query_id, document_id),
            )
            for record in records:
                connection.execute(
                    """
                    INSERT INTO judgments (
                        owner_role, query_id, document_id, evidence_group_id,
                        relevance_grade, decision_polarity, relation_type, joint_support,
                        spans_json, negative_reason, annotation_note, judgment_status,
                        annotation_version, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        owner_role,
                        query_id,
                        document_id,
                        record["evidence_group_id"],
                        record["relevance_grade"],
                        record["decision_polarity"],
                        record["relation_type"],
                        int(bool(record["joint_support"])),
                        json.dumps(record["spans"], ensure_ascii=False),
                        record["negative_reason"],
                        record["annotation_note"],
                        judgment_status,
                        annotation_version,
                        now,
                    ),
                )
        return self.list_judgments(owner_role=owner_role, query_id=query_id)

    # ----------------------------------------------------------- pool review
    def list_pool_reviews(
        self, owner_role: str | None = None, query_id: str | None = None
    ) -> list[dict[str, Any]]:
        clauses = []
        params: list[Any] = []
        if owner_role is not None:
            clauses.append("owner_role = ?")
            params.append(owner_role)
        if query_id is not None:
            clauses.append("query_id = ?")
            params.append(query_id)
        where = (" WHERE " + " AND ".join(clauses)) if clauses else ""
        with self._connect() as connection:
            rows = connection.execute(
                "SELECT * FROM pool_reviews" + where + " ORDER BY query_id", params
            ).fetchall()
            return [self._row_to_pool_review(row) for row in rows]

    def upsert_pool_review(
        self, *, owner_role: str, record: dict[str, Any]
    ) -> dict[str, Any]:
        now = _now()
        with self._lock, self._connect() as connection:
            connection.execute(
                """
                INSERT INTO pool_reviews (
                    owner_role, query_id, pool_status, checked_all_documents,
                    note, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(owner_role, query_id) DO UPDATE SET
                    pool_status = excluded.pool_status,
                    checked_all_documents = excluded.checked_all_documents,
                    note = excluded.note,
                    updated_at = excluded.updated_at
                """,
                (
                    owner_role,
                    record["query_id"],
                    record["pool_status"],
                    int(bool(record["checked_all_documents"])),
                    record.get("note", ""),
                    now,
                ),
            )
        saved = dict(record)
        saved.update({"owner_role": owner_role, "updated_at": now})
        return saved
