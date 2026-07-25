"""Central configuration for the Knowledge MCP Server.

Every tunable lives here and is overridable via environment variables
(prefix KMCP_) or a .env file. This is the "12-factor app" pattern:
code is identical across dev/staging/prod; only config changes.
"""

from functools import lru_cache
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="KMCP_", env_file=".env", extra="ignore"
    )

    # --- Server identity & transport -------------------------------------
    server_name: str = "knowledge-mcp"
    transport: str = Field(
        default="stdio",
        description="'stdio' for Claude Desktop / local clients, "
        "'streamable-http' for remote deployment.",
    )
    host: str = "0.0.0.0"
    port: int = 8000

    # --- Security ---------------------------------------------------------
    api_keys: str = Field(
        default="",
        description="Comma-separated list of valid API keys for HTTP transport. "
        "Empty = auth disabled (stdio/local dev only).",
    )
    redact_pii: bool = True
    rate_limit_per_minute: int = 60  # per tool, per client

    # --- Data locations ---------------------------------------------------
    docs_dir: Path = PROJECT_ROOT / "data" / "docs"
    chroma_dir: Path = PROJECT_ROOT / "data" / "chroma"
    sqlite_db: Path = PROJECT_ROOT / "data" / "company.db"
    audit_log: Path = PROJECT_ROOT / "data" / "audit.jsonl"

    # --- Retrieval --------------------------------------------------------
    search_top_k: int = 5
    chunk_size: int = 800          # characters per chunk
    chunk_overlap: int = 120

    # --- SQL guardrails ---------------------------------------------------
    sql_row_limit: int = 200
    sql_timeout_seconds: float = 5.0
    sql_allowed_tables: str = Field(
        default="employees,departments,assets,projects",
        description="Comma-separated allowlist. '*' disables the check.",
    )

    @property
    def api_key_set(self) -> set[str]:
        return {k.strip() for k in self.api_keys.split(",") if k.strip()}

    @property
    def allowed_tables(self) -> set[str]:
        return {t.strip().lower() for t in self.sql_allowed_tables.split(",") if t.strip()}


@lru_cache
def get_settings() -> Settings:
    return Settings()
