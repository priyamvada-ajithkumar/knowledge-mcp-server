"""Audit trail: every tool call is recorded as one JSON line.

Why JSONL and not a database? Append-only JSON lines are crash-safe,
trivially shippable to any log pipeline (ELK, Loki, CloudWatch), and
human-readable with `jq`. In an enterprise deployment this file would be
tailed by a log forwarder; the schema is what matters.

Each record answers the compliance questions an auditor asks:
WHO (client id) did WHAT (tool + arguments) WHEN (timestamp),
WHAT CAME BACK (result size + status), and HOW LONG it took.
Arguments are redacted before logging so the audit log itself
never becomes a PII liability.
"""

from __future__ import annotations

import json
import threading
import time
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

from .security import redact

_write_lock = threading.Lock()


class AuditLogger:
    def __init__(self, path: Path):
        self.path = path
        self.path.parent.mkdir(parents=True, exist_ok=True)

    def _write(self, record: dict) -> None:
        line = json.dumps(record, ensure_ascii=False, default=str)
        with _write_lock, self.path.open("a", encoding="utf-8") as fh:
            fh.write(line + "\n")

    @contextmanager
    def tool_call(self, tool: str, client_id: str, arguments: dict):
        """Context manager that times the call and logs success/failure."""
        call_id = uuid.uuid4().hex[:12]
        start = time.perf_counter()
        record: dict = {
            "call_id": call_id,
            "ts": datetime.now(timezone.utc).isoformat(),
            "tool": tool,
            "client_id": client_id,
            "arguments": {k: redact(str(v))[:500] for k, v in arguments.items()},
        }
        try:
            yield record  # tool may attach e.g. record["result_chars"]
            record["status"] = "ok"
        except Exception as exc:  # noqa: BLE001 - we re-raise below
            record["status"] = "error"
            record["error"] = f"{type(exc).__name__}: {exc}"
            raise
        finally:
            record["duration_ms"] = round((time.perf_counter() - start) * 1000, 2)
            self._write(record)

    # --- Simple analytics over the log (powers the `server_stats` tool) ---
    def stats(self, last_n: int = 1000) -> dict:
        if not self.path.exists():
            return {"calls": 0}
        lines = self.path.read_text(encoding="utf-8").strip().splitlines()[-last_n:]
        records = [json.loads(l) for l in lines if l.strip()]
        by_tool: dict[str, dict] = {}
        for r in records:
            t = by_tool.setdefault(
                r["tool"], {"calls": 0, "errors": 0, "total_ms": 0.0}
            )
            t["calls"] += 1
            t["total_ms"] += r.get("duration_ms", 0)
            if r.get("status") == "error":
                t["errors"] += 1
        for t in by_tool.values():
            t["avg_ms"] = round(t["total_ms"] / max(t["calls"], 1), 2)
            del t["total_ms"]
        return {"calls": len(records), "by_tool": by_tool}
