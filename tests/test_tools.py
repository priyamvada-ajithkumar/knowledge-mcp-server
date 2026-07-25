import json

from knowledge_mcp.tools import company_api
from knowledge_mcp.tools.doc_search import DocumentIndex, chunk_text
from knowledge_mcp.tools.sql_query import describe_schema, run_query


def test_chunking_respects_size():
    text = "\n\n".join(f"Paragraph {i} " + "x" * 100 for i in range(20))
    chunks = chunk_text(text, size=400, overlap=50)
    assert all(len(c) <= 400 for c in chunks)
    assert len(chunks) > 1


def test_doc_search_finds_mfa_policy():
    index = DocumentIndex()
    result = json.loads(index.search("Is MFA required for cloud services?"))
    assert result["results"], "expected at least one hit"
    top_sources = [r["source"] for r in result["results"]]
    assert "it_security_policy.md" in top_sources


def test_sql_query_returns_rows_with_redaction():
    result = json.loads(run_query("SELECT name, email FROM employees"))
    assert result["row_count"] == 5
    assert all("[REDACTED:EMAIL]" in r["email"] for r in result["rows"])


def test_sql_row_limit(monkeypatch):
    result = json.loads(run_query("SELECT e1.id FROM employees e1, employees e2"))
    assert result["row_count"] <= 200


def test_schema_only_shows_allowlisted_tables():
    schema = json.loads(describe_schema())
    assert set(schema) <= {"employees", "departments", "assets", "projects"}


def test_ticket_dry_run_creates_nothing(tmp_path, monkeypatch):
    monkeypatch.setattr(company_api, "_TICKETS_FILE", tmp_path / "t.json")
    out = json.loads(company_api.create_ticket({
        "title": "Need GPU workstation",
        "description": "Requesting CUDA workstation for model training.",
        "category": "hardware",
        "requester": "Priya",
    }, dry_run=True))
    assert out["status"] == "dry_run_preview"
    assert not (tmp_path / "t.json").exists()


def test_ticket_idempotency(tmp_path, monkeypatch):
    monkeypatch.setattr(company_api, "_TICKETS_FILE", tmp_path / "t.json")
    payload = {
        "title": "Access to data platform",
        "description": "Need read access to the analytics workspace.",
        "category": "access_request",
        "requester": "Priya",
        "idempotency_key": "abc-123",
    }
    first = json.loads(company_api.create_ticket(payload, dry_run=False))
    second = json.loads(company_api.create_ticket(payload, dry_run=False))
    assert first["status"] == "created"
    assert second["status"] == "already_exists"
    assert first["ticket"]["id"] == second["ticket"]["id"]
