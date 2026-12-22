"""Shared SQLite call ledger, caching, and bounded retry backoff for LLM providers."""
from __future__ import annotations

import random

from pydantic_ai.exceptions import AgentRunError

_EXTRA_COLUMNS = (
    ("output_tokens", "INTEGER"),
    ("status", "TEXT DEFAULT 'ok'"),
    ("input_tokens", "INTEGER"),
    ("latency_ms", "INTEGER"),
    ("model", "TEXT"),
)
RETRY_STATUSES = frozenset({429, 500, 502, 503, 504})


def retry_delay(headers, attempt: int, cap: float = 2.0) -> float:
    """Honor numeric Retry-After capped at `cap`, else short jittered exponential backoff."""
    raw = (headers or {}).get("retry-after", "") if headers else ""
    text = str(raw).strip()
    if text:
        try:
            return min(cap, max(0.0, float(text)))
        except ValueError:
            pass
    return min(cap, 0.25 * (2 ** attempt) + random.uniform(0.0, 0.1))


class CallLedger:
    def __init__(self, db, table: str, limit: int):
        self.db = db
        self.table = table
        self.limit = limit
        db.execute(
            f"CREATE TABLE IF NOT EXISTS {table} ("
            "digest TEXT, decision TEXT, tokens INTEGER, output_tokens INTEGER, "
            "status TEXT DEFAULT 'ok', input_tokens INTEGER, latency_ms INTEGER, model TEXT)"
        )
        existing = {col[1] for col in db.execute(f"PRAGMA table_info({table})")}
        for name, spec in _EXTRA_COLUMNS:
            if name not in existing:
                db.execute(f"ALTER TABLE {table} ADD COLUMN {name} {spec}")

    def get(self, digest: str) -> str | None:
        row = self.db.execute(
            f"SELECT decision FROM {self.table} "
            "WHERE digest=? AND decision IS NOT NULL AND coalesce(status, 'ok')='ok'",
            (digest,),
        ).fetchone()
        return row[0] if row else None

    def reserve(self, digest: str, provider_label: str) -> int:
        # Reserve before dispatch. Even a timed-out request can be billed.
        with self.db:
            cur = self.db.execute(
                f"INSERT INTO {self.table}(digest, status) SELECT ?, 'pending' WHERE "
                f"(SELECT count(*) FROM {self.table}) < ?",
                (digest, self.limit),
            )
            if not cur.rowcount:
                raise AgentRunError(f"{provider_label} pilot limit reached")
            return cur.lastrowid

    def finish(
        self,
        rowid: int,
        *,
        decision_json: str,
        input_tokens: int | None,
        output_tokens: int | None,
        latency_ms: int,
        model: str,
    ) -> None:
        total = (input_tokens + output_tokens) if (
            isinstance(input_tokens, int) and isinstance(output_tokens, int)
        ) else None
        with self.db:
            self.db.execute(
                f"UPDATE {self.table} SET decision=?, tokens=?, input_tokens=?, "
                "output_tokens=?, status='ok', latency_ms=?, model=? WHERE rowid=?",
                (decision_json, total, input_tokens, output_tokens, latency_ms, model, rowid),
            )

    def fail(self, rowid: int, *, latency_ms: int, model: str) -> None:
        with self.db:
            self.db.execute(
                f"UPDATE {self.table} SET status='error', latency_ms=?, model=? WHERE rowid=?",
                (latency_ms, model, rowid),
            )

    def ok_token_totals(self) -> tuple[int | None, int | None, int]:
        return self.db.execute(
            f"SELECT sum(tokens), sum(output_tokens), count(*) - count(output_tokens) "
            f"FROM {self.table} WHERE coalesce(status, 'ok')='ok' AND tokens IS NOT NULL"
        ).fetchone()

    def usage(self, cache_hits: int) -> dict:
        attempts, tokens, failed = self.db.execute(
            f"SELECT count(*), coalesce(sum(tokens), 0), "
            f"coalesce(sum(CASE WHEN status IN ('error', 'failed') THEN 1 ELSE 0 END), 0) "
            f"FROM {self.table}"
        ).fetchone()
        return dict(
            attempts=attempts,
            cache_hits=cache_hits,
            failed_attempts=failed,
            limit=self.limit,
            reported_tokens=tokens,
        )
