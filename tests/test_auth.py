"""API-key auth is enforced on the HTTP transport.

Regression guard: the auth function existed but was never wired into the
request path, so the streamable-http endpoint accepted unauthenticated
requests. These tests exercise the middleware directly.
"""
from starlette.applications import Starlette
from starlette.responses import PlainTextResponse
from starlette.routing import Route
from starlette.testclient import TestClient

from knowledge_mcp.security import ApiKeyAuthMiddleware, extract_bearer


def _client(valid_keys):
    async def ok(request):
        return PlainTextResponse("ok")

    app = Starlette(routes=[Route("/mcp", ok, methods=["GET", "POST"])])
    app.add_middleware(ApiKeyAuthMiddleware, valid_keys=valid_keys)
    return TestClient(app)


def test_rejects_missing_key():
    assert _client({"secret"}).get("/mcp").status_code == 401


def test_rejects_wrong_key():
    r = _client({"secret"}).get("/mcp", headers={"Authorization": "Bearer nope"})
    assert r.status_code == 401


def test_accepts_valid_key():
    r = _client({"secret"}).get("/mcp", headers={"Authorization": "Bearer secret"})
    assert r.status_code == 200


def test_auth_disabled_when_no_keys_configured():
    # Empty key set = local/stdio dev: middleware must not block.
    assert _client(set()).get("/mcp").status_code == 200


def test_extract_bearer():
    assert extract_bearer("Bearer abc") == "abc"
    assert extract_bearer("bearer abc") == "abc"
    assert extract_bearer("Basic abc") is None
    assert extract_bearer("abc") is None
    assert extract_bearer(None) is None
    assert extract_bearer("Bearer   ") is None
