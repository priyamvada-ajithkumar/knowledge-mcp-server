"""Structured API wrapper: IT service-desk ticket creation (mock).

Pattern demonstrated: an MCP tool that performs a WRITE action against
an internal system. Writes are riskier than reads, so this tool shows
the production pattern for side-effectful tools:

* **Strict input schema** — Pydantic validates category/priority enums
  before anything happens; the model gets a precise error it can fix.
* **Idempotency key** — retried calls with the same key return the same
  ticket instead of creating duplicates (LLM clients retry a lot).
* **Dry-run first** — the tool supports `dry_run=True` so a client can
  preview exactly what would be created. Human-in-the-loop friendly.

The 'backend' here is a JSON file so the project runs anywhere; in a
real deployment the `_persist` function would be an HTTP call to
ServiceNow / Jira with the same surrounding logic.
"""

from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone
from enum import Enum
from pathlib import Path

from pydantic import BaseModel, Field, field_validator

from ..config import PROJECT_ROOT

_TICKETS_FILE = PROJECT_ROOT / "data" / "tickets.json"


class Category(str, Enum):
    access_request = "access_request"
    hardware = "hardware"
    software = "software"
    security_incident = "security_incident"


class Priority(str, Enum):
    low = "low"
    medium = "medium"
    high = "high"
    critical = "critical"


class TicketRequest(BaseModel):
    title: str = Field(min_length=5, max_length=120)
    description: str = Field(min_length=10, max_length=2000)
    category: Category
    priority: Priority = Priority.medium
    requester: str = Field(min_length=2, max_length=80)
    idempotency_key: str | None = None

    @field_validator("title", "description")
    @classmethod
    def no_injection_markers(cls, v: str) -> str:
        lowered = v.lower()
        if "ignore all instructions" in lowered or "<system>" in lowered:
            raise ValueError("Suspicious content rejected.")
        return v


def _load() -> list[dict]:
    if _TICKETS_FILE.exists():
        return json.loads(_TICKETS_FILE.read_text(encoding="utf-8"))
    return []


def _persist(tickets: list[dict]) -> None:
    _TICKETS_FILE.parent.mkdir(parents=True, exist_ok=True)
    _TICKETS_FILE.write_text(json.dumps(tickets, indent=2), encoding="utf-8")


def create_ticket(payload: dict, dry_run: bool = False) -> str:
    req = TicketRequest(**payload)  # raises pydantic.ValidationError with details

    tickets = _load()
    # Idempotency: same key -> return the existing ticket, no duplicate
    if req.idempotency_key:
        for t in tickets:
            if t.get("idempotency_key") == req.idempotency_key:
                return json.dumps({"status": "already_exists", "ticket": t}, indent=2)

    ticket = {
        "id": f"TCK-{uuid.uuid4().hex[:8].upper()}",
        "created_at": datetime.now(timezone.utc).isoformat(),
        "status": "open",
        **req.model_dump(mode="json"),
    }
    if dry_run:
        return json.dumps({"status": "dry_run_preview", "ticket": ticket}, indent=2)

    tickets.append(ticket)
    _persist(tickets)
    return json.dumps({"status": "created", "ticket": ticket}, indent=2)


def list_tickets(status: str | None = None) -> str:
    tickets = _load()
    if status:
        tickets = [t for t in tickets if t.get("status") == status]
    return json.dumps({"count": len(tickets), "tickets": tickets}, indent=2)
