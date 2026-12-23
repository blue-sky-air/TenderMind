"""Vector index prototypes for P3 effect-first retrieval.

Two local-backend options are provided so PostgreSQL pgvector can be compared
with a process-local NumPy index under the same records and query vectors:

* ``InMemoryVectorIndex``: smallest deployment footprint, project-filtered
  brute-force cosine search. Suitable for small project corpora and offline
  evaluation.
* ``PgVectorIndex``: PostgreSQL + pgvector schema with project/document/
  revision metadata and explicit cleanup helpers. Requires the optional
  ``psycopg`` dependency and a PostgreSQL server with the ``vector`` extension.

Both indexes only store embedding metadata/vectors, never raw passage text.
"""

from __future__ import annotations

import json
import re
import time
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from typing import Any, Protocol

_IDENTIFIER_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


@dataclass(frozen=True)
class VectorRecord:
    project_id: str
    document_id: str
    page_number: int
    block_id: str
    material_type: str
    embedding: Any
    document_sha256: str = ""
    parse_revision: str = ""


@dataclass(frozen=True)
class VectorSearchHit:
    document_id: str
    page_number: int
    block_id: str
    material_type: str
    score: float


class VectorIndex(Protocol):
    def search(
        self,
        *,
        project_id: str,
        query_embedding: Sequence[float],
        top_k: int,
        allowed_material_types: set[str] | None = None,
    ) -> list[VectorSearchHit]: ...

    def count(self) -> int: ...

    def stats(self) -> dict[str, Any]: ...


class InMemoryVectorIndex:
    """Project-filtered cosine index backed by a NumPy matrix."""

    def __init__(self) -> None:
        self._records: list[VectorRecord] = []
        self._matrix: Any = None
        self._project_indices: dict[str, list[int]] = {}
        self._build_seconds = 0.0
        self._size_bytes = 0

    @property
    def records(self) -> list[VectorRecord]:
        return list(self._records)

    def build(self, records: Iterable[VectorRecord]) -> dict[str, Any]:
        import numpy as np

        started = time.perf_counter()
        items = list(records)
        if not items:
            self._records = []
            self._matrix = None
            self._project_indices = {}
            self._size_bytes = 0
            self._build_seconds = time.perf_counter() - started
            return self.stats()
        matrix = np.asarray(
            [np.asarray(item.embedding, dtype=np.float32) for item in items],
            dtype=np.float32,
        )
        if matrix.ndim != 2:
            raise ValueError("embedding matrix must be 2-dimensional")
        norms = np.linalg.norm(matrix, axis=1, keepdims=True)
        norms[norms == 0] = 1.0
        matrix = matrix / norms
        self._records = items
        self._matrix = matrix
        self._project_indices = {}
        for index, record in enumerate(items):
            self._project_indices.setdefault(record.project_id, []).append(index)
        metadata_bytes = sum(
            len(item.document_id) + len(item.block_id) + len(item.material_type) for item in items
        )
        self._size_bytes = int(matrix.nbytes) + metadata_bytes + len(items) * 96
        self._build_seconds = time.perf_counter() - started
        return self.stats()

    def _ensure_built(self) -> None:
        if self._matrix is None and not self._records:
            return
        if self._matrix is None:
            self.build(self._records)

    def search(
        self,
        *,
        project_id: str,
        query_embedding: Sequence[float],
        top_k: int,
        allowed_material_types: set[str] | None = None,
    ) -> list[VectorSearchHit]:
        import numpy as np

        self._ensure_built()
        if top_k <= 0 or self._matrix is None:
            return []
        candidate_indices = self._project_indices.get(project_id)
        if not candidate_indices:
            return []
        indices = np.asarray(candidate_indices, dtype=np.int64)
        if allowed_material_types is not None:
            mask = np.asarray(
                [
                    self._records[int(index)].material_type in allowed_material_types
                    for index in indices
                ],
                dtype=bool,
            )
            indices = indices[mask]
            if len(indices) == 0:
                return []
        query = np.asarray(query_embedding, dtype=np.float32)
        norm = float(np.linalg.norm(query))
        if norm == 0:
            return []
        query = query / norm
        scores = self._matrix[indices] @ query
        order = np.argsort(-scores, kind="stable")[:top_k]
        hits: list[VectorSearchHit] = []
        for position in order:
            record = self._records[int(indices[int(position)])]
            hits.append(
                VectorSearchHit(
                    document_id=record.document_id,
                    page_number=record.page_number,
                    block_id=record.block_id,
                    material_type=record.material_type,
                    score=float(scores[int(position)]),
                )
            )
        return hits

    def delete_document(self, document_id: str) -> int:
        remaining = [record for record in self._records if record.document_id != document_id]
        removed = len(self._records) - len(remaining)
        if removed:
            self.build(remaining)
        return removed

    def delete_project(self, project_id: str) -> int:
        remaining = [record for record in self._records if record.project_id != project_id]
        removed = len(self._records) - len(remaining)
        if removed:
            self.build(remaining)
        return removed

    def count(self) -> int:
        return len(self._records)

    def stats(self) -> dict[str, Any]:
        dimension = int(self._matrix.shape[1]) if self._matrix is not None else 0
        return {
            "backend": "in_memory_numpy",
            "rows": len(self._records),
            "dimension": dimension,
            "build_seconds": round(self._build_seconds, 6),
            "index_size_bytes": self._size_bytes,
            "persistent": False,
        }


def _vector_literal(values: Sequence[float]) -> str:
    return "[" + ",".join(f"{float(value):.8g}" for value in values) + "]"


def _validate_table_name(table_name: str) -> str:
    if not _IDENTIFIER_RE.match(table_name):
        raise ValueError(f"invalid pgvector table name: {table_name!r}")
    return table_name


class PgVectorIndex:
    """PostgreSQL pgvector-backed vector index for prototype benchmarks.

    The table stores ``document_sha256`` and ``parse_revision`` so callers can
    expire/rebuild stale embeddings when a document or parser revision changes.
    ``delete_document``/``delete_project`` provide the cascade cleanup hooks
    required by the architecture plan.
    """

    def __init__(
        self,
        dsn: str,
        *,
        table_name: str = "p3_block_embeddings",
        dimension: int | None = None,
    ) -> None:
        self.dsn = dsn
        self.table_name = _validate_table_name(table_name)
        self.dimension = dimension
        self._insert_seconds = 0.0
        self._index_seconds = 0.0
        self._hnsw_enabled = False
        self._rows = 0
        self._table_size_bytes = 0
        self._index_size_bytes = 0
        self._ef_search = 40
        self._connection: Any = None

    def _connect(self) -> Any:
        if self._connection is None or getattr(self._connection, "closed", False):
            import psycopg

            self._connection = psycopg.connect(self.dsn, autocommit=True)
        return self._connection

    def close(self) -> None:
        if self._connection is not None and not getattr(self._connection, "closed", False):
            self._connection.close()
        self._connection = None

    def ensure_extension(self) -> None:
        with self._connect().cursor() as cursor:
            cursor.execute("CREATE EXTENSION IF NOT EXISTS vector")

    def build(
        self,
        records: Iterable[VectorRecord],
        *,
        recreate: bool = True,
        create_hnsw: bool = False,
        hnsw_m: int = 16,
        hnsw_ef_construction: int = 64,
        batch_size: int = 1000,
    ) -> dict[str, Any]:
        items = list(records)
        if not items:
            raise ValueError("cannot build pgvector index from empty records")
        first_embedding = list(items[0].embedding)
        dimension = int(self.dimension or len(first_embedding))
        for item in items:
            if len(item.embedding) != dimension:
                raise ValueError("all vector records must have the same dimension")
        self.dimension = dimension
        self.ensure_extension()
        connection = self._connect()
        quoted_table = f'"{self.table_name}"'
        with connection.cursor() as cursor:
            if recreate:
                cursor.execute(f"DROP TABLE IF EXISTS {quoted_table}")
            cursor.execute(
                f"""
                CREATE TABLE IF NOT EXISTS {quoted_table} (
                    document_id text NOT NULL,
                    page_number integer NOT NULL,
                    block_id text NOT NULL,
                    project_id text NOT NULL,
                    material_type text NOT NULL,
                    document_sha256 text NOT NULL DEFAULT '',
                    parse_revision text NOT NULL DEFAULT '',
                    embedding vector({dimension}) NOT NULL,
                    PRIMARY KEY (document_id, page_number, block_id)
                )
                """
            )
            cursor.execute(
                f"CREATE INDEX IF NOT EXISTS {self.table_name}_project_idx "
                f"ON {quoted_table} (project_id)"
            )
            cursor.execute(f"TRUNCATE {quoted_table}")
            insert_sql = (
                f"INSERT INTO {quoted_table} "
                "(document_id, page_number, block_id, project_id, material_type, "
                "document_sha256, parse_revision, embedding) "
                "VALUES (%s, %s, %s, %s, %s, %s, %s, %s::vector)"
            )
            started = time.perf_counter()
            for start in range(0, len(items), max(1, batch_size)):
                batch = items[start : start + max(1, batch_size)]
                params = [
                    (
                        item.document_id,
                        int(item.page_number),
                        item.block_id,
                        item.project_id,
                        item.material_type,
                        item.document_sha256,
                        item.parse_revision,
                        _vector_literal(item.embedding),
                    )
                    for item in batch
                ]
                cursor.executemany(insert_sql, params)
            self._insert_seconds = time.perf_counter() - started
            self._index_seconds = 0.0
            self._hnsw_enabled = False
            if create_hnsw:
                index_name = f"{self.table_name}_hnsw_idx"
                started_index = time.perf_counter()
                cursor.execute(
                    f"CREATE INDEX IF NOT EXISTS {index_name} ON {quoted_table} "
                    f"USING hnsw (embedding vector_cosine_ops) "
                    f"WITH (m = {int(hnsw_m)}, ef_construction = {int(hnsw_ef_construction)})"
                )
                cursor.execute(f"ANALYZE {quoted_table}")
                self._index_seconds = time.perf_counter() - started_index
                self._hnsw_enabled = True
            cursor.execute(f"SELECT count(*) FROM {quoted_table}")
            row = cursor.fetchone()
            self._rows = int(row[0]) if row else 0
            self._refresh_sizes(cursor)
        return self.stats()

    def create_hnsw_index(
        self,
        *,
        hnsw_m: int = 16,
        hnsw_ef_construction: int = 64,
    ) -> dict[str, Any]:
        connection = self._connect()
        quoted_table = f'"{self.table_name}"'
        index_name = f"{self.table_name}_hnsw_idx"
        with connection.cursor() as cursor:
            started = time.perf_counter()
            cursor.execute(
                f"CREATE INDEX IF NOT EXISTS {index_name} ON {quoted_table} "
                f"USING hnsw (embedding vector_cosine_ops) "
                f"WITH (m = {int(hnsw_m)}, ef_construction = {int(hnsw_ef_construction)})"
            )
            cursor.execute(f"ANALYZE {quoted_table}")
            self._index_seconds = time.perf_counter() - started
            self._hnsw_enabled = True
            self._refresh_sizes(cursor)
        return self.stats()

    def _refresh_sizes(self, cursor: Any) -> None:
        quoted_table = f'"{self.table_name}"'
        cursor.execute(f"SELECT pg_total_relation_size('{quoted_table}')")
        row = cursor.fetchone()
        self._table_size_bytes = int(row[0]) if row else 0
        self._index_size_bytes = 0
        index_name = f"{self.table_name}_hnsw_idx"
        cursor.execute(
            "SELECT to_regclass(%s)",
            (f'"{index_name}"',),
        )
        row = cursor.fetchone()
        if row and row[0]:
            cursor.execute("SELECT pg_relation_size(%s)", (f'"{index_name}"',))
            index_row = cursor.fetchone()
            if index_row:
                self._index_size_bytes = int(index_row[0])

    def search(
        self,
        *,
        project_id: str,
        query_embedding: Sequence[float],
        top_k: int,
        allowed_material_types: set[str] | None = None,
        ef_search: int | None = None,
    ) -> list[VectorSearchHit]:
        if top_k <= 0:
            return []
        connection = self._connect()
        quoted_table = f'"{self.table_name}"'
        literal = _vector_literal(query_embedding)
        params: list[Any] = [literal, project_id, literal, int(top_k)]
        material_filter = ""
        if allowed_material_types is not None:
            if not allowed_material_types:
                return []
            material_filter = " AND material_type = ANY(%s)"
            # psycopg accepts a Python list for text[].
            params.insert(3, sorted(allowed_material_types))
        sql = (
            f"SELECT document_id, page_number, block_id, material_type, "
            f"1 - (embedding <=> %s::vector) AS score FROM {quoted_table} "
            f"WHERE project_id = %s{material_filter} "
            f"ORDER BY embedding <=> %s::vector LIMIT %s"
        )
        with connection.cursor() as cursor:
            if ef_search is not None:
                cursor.execute(f"SET hnsw.ef_search = {int(ef_search)}")
            cursor.execute(sql, params)
            rows = cursor.fetchall()
        return [
            VectorSearchHit(
                document_id=row[0],
                page_number=int(row[1]),
                block_id=row[2],
                material_type=row[3],
                score=float(row[4]),
            )
            for row in rows
        ]

    def explain(
        self,
        *,
        project_id: str,
        query_embedding: Sequence[float],
        top_k: int,
    ) -> dict[str, Any]:
        connection = self._connect()
        quoted_table = f'"{self.table_name}"'
        literal = _vector_literal(query_embedding)
        sql = (
            f"EXPLAIN (FORMAT JSON) SELECT document_id FROM {quoted_table} "
            f"WHERE project_id = %s ORDER BY embedding <=> %s::vector LIMIT %s"
        )
        with connection.cursor() as cursor:
            cursor.execute(sql, (project_id, literal, int(top_k)))
            row = cursor.fetchone()
        return json.loads(json.dumps(row[0] if row else []))

    def delete_document(self, document_id: str) -> int:
        quoted_table = f'"{self.table_name}"'
        with self._connect().cursor() as cursor:
            cursor.execute(f"DELETE FROM {quoted_table} WHERE document_id = %s", (document_id,))
            removed = cursor.rowcount
            cursor.execute(f"SELECT count(*) FROM {quoted_table}")
            row = cursor.fetchone()
            self._rows = int(row[0]) if row else 0
        return int(removed or 0)

    def delete_project(self, project_id: str) -> int:
        quoted_table = f'"{self.table_name}"'
        with self._connect().cursor() as cursor:
            cursor.execute(f"DELETE FROM {quoted_table} WHERE project_id = %s", (project_id,))
            removed = cursor.rowcount
            cursor.execute(f"SELECT count(*) FROM {quoted_table}")
            row = cursor.fetchone()
            self._rows = int(row[0]) if row else 0
        return int(removed or 0)

    def drop(self) -> None:
        with self._connect().cursor() as cursor:
            cursor.execute(f'DROP TABLE IF EXISTS "{self.table_name}"')
        self._rows = 0

    def count(self) -> int:
        with self._connect().cursor() as cursor:
            cursor.execute(f'SELECT count(*) FROM "{self.table_name}"')
            row = cursor.fetchone()
            self._rows = int(row[0]) if row else 0
        return self._rows

    def stats(self) -> dict[str, Any]:
        return {
            "backend": "pgvector",
            "rows": self._rows,
            "dimension": int(self.dimension or 0),
            "insert_seconds": round(self._insert_seconds, 6),
            "index_seconds": round(self._index_seconds, 6),
            "hnsw_enabled": self._hnsw_enabled,
            "table_total_size_bytes": self._table_size_bytes,
            "hnsw_index_size_bytes": self._index_size_bytes,
            "build_seconds": round(self._insert_seconds + self._index_seconds, 6),
            "persistent": True,
        }
