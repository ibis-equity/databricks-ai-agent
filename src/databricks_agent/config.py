import os
import re
from urllib.parse import urlparse

from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

IDENTIFIER = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


def qualified_table(value: str) -> str:
    parts = value.split(".")
    if len(parts) != 3 or not all(IDENTIFIER.fullmatch(part) for part in parts):
        raise ValueError("Table must be a catalog.schema.table with simple SQL identifiers")
    return ".".join(f"`{part}`" for part in parts)


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    databricks_host: str
    databricks_token: SecretStr | None = None
    sql_warehouse_id: str = Field(min_length=1)
    model_endpoint: str = Field(min_length=1)
    catalog: str = "main"
    schema_name: str = "ai_agent"
    allowed_tables: list[str] = Field(min_length=1)
    api_key: SecretStr
    mcp_server_url: str = Field(
        default_factory=lambda: (
            f"http://127.0.0.1:{os.environ.get('DATABRICKS_APP_PORT', '8000')}/mcp/"
        )
    )
    mcp_databricks_auth: bool = False
    enable_pipeline_runs: bool = False
    allowed_pipeline_ids: list[str] = Field(default_factory=list)
    request_timeout_seconds: float = Field(default=60, gt=0, le=300)
    sql_timeout_seconds: float = Field(default=120, gt=0, le=600)
    max_agent_steps: int = Field(default=8, ge=1, le=20)
    max_tool_calls: int = Field(default=16, ge=1, le=40)
    max_result_rows: int = Field(default=100, ge=1, le=1000)
    max_tool_result_chars: int = Field(default=20000, ge=1000, le=100000)

    @field_validator("databricks_host")
    @classmethod
    def validate_host(cls, value: str) -> str:
        parsed = urlparse(value)
        if (
            parsed.scheme != "https"
            or not parsed.hostname
            or parsed.username
            or parsed.password
            or parsed.path not in ("", "/")
            or parsed.query
            or parsed.fragment
        ):
            raise ValueError("DATABRICKS_HOST must be an HTTPS workspace origin")
        return value.rstrip("/")

    @field_validator("mcp_server_url")
    @classmethod
    def validate_mcp_url(cls, value: str) -> str:
        parsed = urlparse(value)
        local = parsed.hostname in {"localhost", "127.0.0.1", "::1"}
        if (
            not parsed.hostname
            or parsed.username
            or parsed.password
            or parsed.fragment
            or (parsed.scheme != "https" and not (parsed.scheme == "http" and local))
        ):
            raise ValueError("MCP_SERVER_URL requires HTTPS except for localhost")
        return value

    @field_validator("api_key")
    @classmethod
    def validate_key(cls, value: SecretStr) -> SecretStr:
        if len(value.get_secret_value()) < 32:
            raise ValueError("API_KEY must contain at least 32 characters")
        return value

    @field_validator("catalog", "schema_name")
    @classmethod
    def validate_identifier(cls, value: str) -> str:
        if not IDENTIFIER.fullmatch(value):
            raise ValueError("Expected a simple SQL identifier")
        return value

    @field_validator("allowed_tables")
    @classmethod
    def validate_tables(cls, values: list[str]) -> list[str]:
        for value in values:
            qualified_table(value)
        return list(dict.fromkeys(values))

    @field_validator("allowed_pipeline_ids")
    @classmethod
    def validate_pipeline_ids(cls, values: list[str]) -> list[str]:
        if any(not re.fullmatch(r"[A-Za-z0-9-]+", value) for value in values):
            raise ValueError("Invalid pipeline ID")
        return values

    @model_validator(mode="after")
    def validate_pipeline_config(self) -> "Settings":
        if self.mcp_databricks_auth:
            hostname = urlparse(self.mcp_server_url).hostname or ""
            if not hostname.endswith(".databricksapps.com"):
                raise ValueError("MCP Databricks auth is restricted to Databricks Apps URLs")
        if self.enable_pipeline_runs and not self.allowed_pipeline_ids:
            raise ValueError("Pipeline runs require a nonempty ALLOWED_PIPELINE_IDS")
        return self
