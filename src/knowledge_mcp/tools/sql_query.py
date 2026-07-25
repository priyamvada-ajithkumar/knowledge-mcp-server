"""Read-only SQL tool with defense-in-depth guardrails.

An LLM writing SQL against company data is powerful and dangerous, so we
stack FIVE independent layers — any single layer failing still leaves
the database safe:

1. **Statement validation** — reject anything that is not a single
   SELECT (no DML/DDL, no multi-statement `;` chains, no PRAGMA/ATTACH).
2. **Table allowlist** — the query may only touch configured tables.
3. **Read-only connection** — SQLite opened with `mode=ro` URI +
   `PRAGMA query_only=ON`. Even if validation is bypassed, writes fail
   at the engine level.
4. **Row limit** — results are capped server-side, never trusting the
   model to add its own LIMIT.
5. **Timeout** — a progress-handler interrupts runaway queries.

Layers 1-2 are policy (fast, clear errors); layers 3-5 are enforcement.
"""

from __future__ import annotations

import json
import re
import sqlite3
import time

from ..config import get_settings
from ..security import redact

_FORBIDDEN = re.compile(
    r"\b(insert|update|delete|drop|alter|create|replace|attach|detach|"
    r"pragma|vacuum|reindex|grant|revoke|truncate)\b",
    re.IGNORECASE,
)
# identifiers following FROM/JOIN — good enough for guardrail purposes;
# the read-only connection is the real enforcement layer.
_TABLE_REF = re.compile(r"\b(?:from|join)\s+([\"'`\[]?)([\w.]+)\1", re.IGNORECASE)


class SQLGuardError(ValueError):
    """Raised when a query violates a guardrail (message is user-facing)."""


def validate_query(sql: str, allowed_tables: set[str]) -> None:
    stripped = sql.strip().rstrip(";").strip()
    if ";" in stripped:
        raise SQLGuardError("Multiple statements are not allowed.")
    if not re.match(r"^\s*(select|with)\b", stripped, re.IGNORECASE):
        raise SQLGuardError("Only read-only SELECT queries are allowed.")
    if _FORBIDDEN.search(stripped):
        raise SQLGuardError("Query contains a forbidden keyword (read-only access).")
    if "*" not in allowed_tables:
        # Names defined in a WITH clause are query-local, not real tables
        cte_names = {
            m.group(1).lower()
            for m in re.finditer(r"\b(\w+)\s+as\s*\(", stripped, re.IGNORECASE)
        }
        for _, table in _TABLE_REF.findall(stripped):
            base = table.split(".")[-1].lower()
            if base in cte_names:
                continue
            if base not in allowed_tables:
                raise SQLGuardError(
                    f"Table '{base}' is not in the allowlist "
                    f"({', '.join(sorted(allowed_tables))})."
                )


def run_query(sql: str) -> str:
    settings = get_settings()
    validate_query(sql, settings.allowed_tables)

    if not settings.sqlite_db.exists():
        raise SQLGuardError(
            f"Database not found at {settings.sqlite_db}. "
            "Run `python data/seed_db.py` first."
        )

    # Layer 3: engine-level read-only
    conn = sqlite3.connect(
        f"file:{settings.sqlite_db}?mode=ro", uri=True, timeout=settings.sql_timeout_seconds
    )
    try:
        conn.execute("PRAGMA query_only=ON")
        # Layer 5: cooperative timeout via progress handler
        deadline = time.monotonic() + settings.sql_timeout_seconds
        conn.set_progress_handler(
            lambda: 1 if time.monotonic() > deadline else 0, 10_000
        )
        cursor = conn.execute(sql.strip().rstrip(";"))
        columns = [d[0] for d in cursor.description] if cursor.description else []
        rows = cursor.fetchmany(settings.sql_row_limit)  # Layer 4
        truncated = cursor.fetchone() is not None

        data = [dict(zip(columns, row)) for row in rows]
        payload = json.dumps(
            {
                "columns": columns,
                "row_count": len(data),
                "truncated_at_limit": truncated,
                "rows": data,
            },
            ensure_ascii=False,
            indent=2,
            default=str,
        )
        return redact(payload) if settings.redact_pii else payload
    except sqlite3.OperationalError as exc:
        if "interrupted" in str(exc).lower():
            raise SQLGuardError(
                f"Query exceeded the {settings.sql_timeout_seconds}s time limit."
            ) from exc
        raise SQLGuardError(f"SQL error: {exc}") from exc
    finally:
        conn.close()


def describe_schema() -> str:
    """Return the allowed tables and their columns — the model needs the
    schema to write correct queries, and exposing it explicitly is safer
    than letting the model guess or probe."""
    settings = get_settings()
    conn = sqlite3.connect(f"file:{settings.sqlite_db}?mode=ro", uri=True)
    try:
        schema: dict[str, list[dict]] = {}
        tables = conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table'"
        ).fetchall()
        for (name,) in tables:
            if "*" not in settings.allowed_tables and name.lower() not in settings.allowed_tables:
                continue
            cols = conn.execute(f"PRAGMA table_info({name})").fetchall()
            schema[name] = [{"column": c[1], "type": c[2]} for c in cols]
        return json.dumps(schema, indent=2)
    finally:
        conn.close()
