# Knowledge MCP Server

A production-grade [Model Context Protocol](https://modelcontextprotocol.io) server that exposes enterprise knowledge to any MCP client (Claude Desktop, Claude Code, IDEs) — with the security layers a real company would require.

## What it does

| Tool | Description |
|---|---|
| `search_documents` | RAG-style retrieval over the company knowledge base (vector search via ChromaDB, keyword fallback) |
| `get_database_schema` | Exposes the allowlisted database schema so the model writes correct SQL |
| `query_database` | Read-only SQL with 5 layers of guardrails |
| `create_it_ticket` | Write-action pattern: strict schema, dry-run preview, idempotency keys |
| `list_it_tickets` | List service-desk tickets |
| `server_stats` | Live per-tool call counts, error rates, and latency from the audit log |

## Production features

- **PII redaction** — emails, phones, IBANs, ID numbers are stripped from every tool output before they reach the model context (GDPR data minimization).
- **Prompt-injection hardening** — retrieved documents are sanitized and wrapped in `<retrieved trust="untrusted">` delimiters.
- **SQL defense-in-depth** — statement validation → table allowlist → engine-level read-only connection → row limit → query timeout.
- **Audit logging** — every call recorded as JSONL: who, what, when, duration, status. Arguments are redacted before logging.
- **Rate limiting** — per-tool token bucket.
- **API-key auth** — constant-time comparison, for HTTP deployments.
- **Dual transport** — `stdio` for local clients, `streamable-http` for remote deployment behind Docker.

## Quickstart (local, Claude Desktop)

```bash
git clone <this repo> && cd knowledge-mcp-server
pip install -r requirements.txt
python data/seed_db.py                 # demo database
python -m knowledge_mcp.ingest         # optional: build vector index
PYTHONPATH=src python -m knowledge_mcp.server   # sanity check, Ctrl+C to stop
```

Then add the server to Claude Desktop (`claude_desktop_config.example.json` shows the snippet — Settings → Developer → Edit Config), restart Claude Desktop, and ask things like:

> *"Is MFA mandatory for cloud services here?"*
> *"Which employees are in the AI Transformation department?"*
> *"Create a hardware ticket for a GPU workstation."*

## See it run without the GUI

`data/demo_client.py` is a small MCP client that spawns the server over stdio — the
same transport Claude Desktop uses — and drives the full demo (RAG search, PII
redaction, the SQL guardrail, dry-run vs. confirmed ticket, live stats):

```bash
PYTHONPATH=src python data/demo_client.py
```

## Remote deployment (Docker)

```bash
KMCP_API_KEYS=your-secret-key docker compose up --build
# MCP endpoint: http://localhost:8000/mcp
```

## Tests

```bash
PYTHONPATH=src pytest tests/ -v      # 30 tests: guardrails, redaction, auth, rate limits, tools
```

## Architecture

```
MCP client (Claude Desktop / Code)
        │  JSON-RPC (stdio or streamable-http)
        ▼
   FastMCP server ── rate limiter ── audit logger (JSONL)
        │
   ┌────┴─────────┬──────────────────┐
   ▼              ▼                  ▼
doc_search     sql_query        company_api
(ChromaDB /   (read-only,       (validated writes,
 keyword)      allowlist,        dry-run, idempotency)
   │           row limit)
   ▼              ▼
PII redaction + untrusted-content wrapping
        │
        ▼
   tool result → model context
```

See **KNOWLEDGE.md** for the full design rationale, concept explanations, and interview preparation.

## License

MIT
