"""Security layer: API-key auth, PII redaction, and rate limiting.

Design notes
------------
* Redaction runs on every tool OUTPUT before it reaches the LLM client.
  Reason: MCP tool results become part of the model's context. If a
  document or database row contains an email address or IBAN, we do not
  want it leaking into a chat transcript. This mirrors GDPR
  data-minimization: the model only sees what it needs.
* Rate limiting is a classic token bucket, in-memory. For a single
  server process this is correct; for horizontal scaling you would move
  the bucket state to Redis (documented trade-off, see KNOWLEDGE.md).
* Prompt-injection defense: retrieved documents are UNTRUSTED. We wrap
  them in delimiters and strip common injection markers so a poisoned
  document cannot masquerade as system instructions.
"""

from __future__ import annotations

import hmac
import re
import threading
import time
from dataclasses import dataclass, field

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import JSONResponse

# ---------------------------------------------------------------------------
# PII redaction
# ---------------------------------------------------------------------------

_PII_PATTERNS: list[tuple[str, re.Pattern]] = [
    ("EMAIL", re.compile(r"\b[\w.+-]+@[\w-]+\.[\w.-]+\b")),
    # E.164-ish and EU-formatted phone numbers (min 8 digits total)
    ("PHONE", re.compile(r"(?<!\w)(\+?\d[\d\s\-/()]{7,}\d)(?!\w)")),
    ("IBAN", re.compile(r"\b[A-Z]{2}\d{2}[A-Z0-9]{11,30}\b")),
    # Simple national-ID style patterns (e.g. 123-45-6789)
    ("ID_NUMBER", re.compile(r"\b\d{3}-\d{2}-\d{4}\b")),
]


def redact(text: str) -> str:
    """Replace PII with typed placeholders, e.g. [REDACTED:EMAIL]."""
    for label, pattern in _PII_PATTERNS:
        text = pattern.sub(f"[REDACTED:{label}]", text)
    return text


# ---------------------------------------------------------------------------
# Untrusted-content sanitization (prompt-injection hardening)
# ---------------------------------------------------------------------------

_INJECTION_MARKERS = re.compile(
    r"(ignore\s+(?:all\s+|any\s+)?(?:previous|above|prior|earlier)?\s*instructions"
    r"|you are now"
    r"|system prompt"
    r"|<\s*/?\s*(system|assistant|instructions?)\s*>)",
    re.IGNORECASE,
)


def sanitize_untrusted(text: str) -> str:
    """Neutralize obvious injection attempts inside retrieved content.

    We do NOT try to be exhaustive (impossible); we defang the cheap
    attacks and rely on clear data/instruction separation for the rest.
    """
    return _INJECTION_MARKERS.sub("[removed]", text)


def wrap_untrusted(text: str, source: str) -> str:
    """Delimit retrieved content so the client model treats it as data."""
    return (
        f"<retrieved source=\"{source}\" trust=\"untrusted\">\n"
        f"{sanitize_untrusted(text)}\n"
        f"</retrieved>"
    )


# ---------------------------------------------------------------------------
# API key auth
# ---------------------------------------------------------------------------


def verify_api_key(provided: str | None, valid_keys: set[str]) -> bool:
    """Constant-time comparison against the configured key set.

    Empty key set = auth disabled (stdio / local development).
    """
    if not valid_keys:
        return True
    if not provided:
        return False
    return any(hmac.compare_digest(provided, k) for k in valid_keys)


def extract_bearer(header: str | None) -> str | None:
    """Pull the token out of an `Authorization: Bearer <token>` header."""
    if not header:
        return None
    scheme, _, token = header.partition(" ")
    if scheme.lower() != "bearer":
        return None
    return token.strip() or None


class ApiKeyAuthMiddleware(BaseHTTPMiddleware):
    """Enforce API-key auth on every HTTP request.

    This is what makes the "API-key auth" feature real for the
    streamable-http transport: without it, verify_api_key is dead code and
    the endpoint is open. stdio needs no auth — it is a local subprocess
    the client already trusts — so this is only mounted for HTTP.

    An empty key set disables auth (local/dev). Otherwise the request must
    carry `Authorization: Bearer <key>` matching a configured key.
    """

    def __init__(self, app, valid_keys: set[str]):
        super().__init__(app)
        self.valid_keys = valid_keys

    async def dispatch(self, request: Request, call_next):
        if self.valid_keys:
            provided = extract_bearer(request.headers.get("authorization"))
            if not verify_api_key(provided, self.valid_keys):
                return JSONResponse(
                    {"error": "unauthorized", "detail": "Valid API key required."},
                    status_code=401,
                )
        return await call_next(request)


# ---------------------------------------------------------------------------
# Rate limiting (token bucket)
# ---------------------------------------------------------------------------


@dataclass
class _Bucket:
    tokens: float
    last_refill: float


@dataclass
class RateLimiter:
    """Per-key token bucket: `capacity` calls per minute, thread-safe."""

    capacity: int = 60
    _buckets: dict[str, _Bucket] = field(default_factory=dict)
    _lock: threading.Lock = field(default_factory=threading.Lock)

    def allow(self, key: str) -> bool:
        now = time.monotonic()
        refill_rate = self.capacity / 60.0  # tokens per second
        with self._lock:
            bucket = self._buckets.get(key)
            if bucket is None:
                bucket = _Bucket(tokens=float(self.capacity), last_refill=now)
                self._buckets[key] = bucket
            # Refill proportionally to elapsed time, capped at capacity
            elapsed = now - bucket.last_refill
            bucket.tokens = min(self.capacity, bucket.tokens + elapsed * refill_rate)
            bucket.last_refill = now
            if bucket.tokens >= 1.0:
                bucket.tokens -= 1.0
                return True
            return False


class RateLimitExceeded(Exception):
    """Raised when a caller exceeds its per-minute budget."""
