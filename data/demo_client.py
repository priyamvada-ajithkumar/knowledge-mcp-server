"""Headless demo driver for the Knowledge MCP Server.

Spawns the server over stdio — exactly the transport Claude Desktop uses —
lists its tools, then runs the six demo steps from KNOWLEDGE.md and prints
each result. Use this to see the server work end-to-end without the GUI:

    PYTHONPATH=src python data/demo_client.py     # bash / git-bash
    $env:PYTHONPATH="src"; python data/demo_client.py   # PowerShell
"""
from __future__ import annotations

import asyncio
import os
import sys

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

SRC = os.path.join(os.path.dirname(__file__), "..", "src")


def rule(title: str) -> None:
    print("\n" + "=" * 70 + f"\n  {title}\n" + "=" * 70)


def show(result) -> None:
    for block in result.content:
        text = getattr(block, "text", None)
        print(text if text is not None else block)


async def main() -> None:
    env = {**os.environ, "PYTHONPATH": os.path.abspath(SRC)}
    params = StdioServerParameters(
        command=sys.executable, args=["-m", "knowledge_mcp.server"], env=env
    )
    async with stdio_client(params) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()

            rule("Tools advertised to the client (what Claude Desktop sees)")
            tools = await session.list_tools()
            for t in tools.tools:
                print(f"  - {t.name}: {t.description.splitlines()[0]}")

            rule("1. RAG search — 'Is MFA mandatory for cloud services?'")
            show(await session.call_tool(
                "search_documents", {"query": "Is MFA mandatory for cloud services?", "top_k": 3}))

            rule("2. Guarded SQL — employees in AI Transformation with emails (PII redacted)")
            show(await session.call_tool("query_database", {"sql": (
                "SELECT e.name, e.email, e.role FROM employees e "
                "JOIN departments d ON e.department_id = d.id "
                "WHERE d.name = 'AI Transformation'")}))

            rule("3. SQL guardrail — 'DELETE the employees table' is refused")
            show(await session.call_tool(
                "query_database", {"sql": "DROP TABLE employees"}))

            rule("4a. Ticket — dry-run preview (nothing created yet)")
            show(await session.call_tool("create_it_ticket", {
                "title": "GPU workstation request",
                "description": "Need a GPU workstation for model fine-tuning.",
                "category": "hardware", "requester": "ben.weber@example.com",
                "priority": "high"}))

            rule("4b. Ticket — confirmed write (dry_run=False)")
            show(await session.call_tool("create_it_ticket", {
                "title": "GPU workstation request",
                "description": "Need a GPU workstation for model fine-tuning.",
                "category": "hardware", "requester": "ben.weber@example.com",
                "priority": "high", "dry_run": False,
                "idempotency_key": "demo-gpu-001"}))

            rule("5. Live server_stats (call counts + latency from the audit log)")
            show(await session.call_tool("server_stats", {}))


if __name__ == "__main__":
    asyncio.run(main())
