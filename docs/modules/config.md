# `src/databricks_agent/config.py`

**Purpose:** loads environment-backed configuration and validates connection
origins, identifiers, allowlists, and operational limits before the app uses
them.

## Imports and table-name validation

- `import os` — Reads the Databricks Apps port from the process environment
  when constructing the default local MCP URL.
- `import re` — Provides regular-expression validation for SQL identifiers
  and pipeline IDs.
- `from urllib.parse import urlparse` — Parses URLs into scheme, host, path,
  user information, query, and fragment components for validation.
- `from pydantic import ...` — Imports field types, secret handling,
  field/model validators, and settings configuration support.
- `IDENTIFIER = re.compile(...)` — Compiles the allowed simple SQL identifier
  pattern once for reuse. It starts with a letter/underscore and then permits
  letters, digits, or underscores.
- `def qualified_table(value: str) -> str:` — Declares a helper that validates
  a three-part Unity Catalog table name and returns a safely quoted SQL form.
- `parts = value.split(".")` — Separates catalog, schema, and table
  components.
- `if len(parts) != 3 or not all(...):` — Requires exactly three parts and
  checks every part against the identifier pattern.
- `raise ValueError(...)` — Rejects names outside the supported
  `catalog.schema.table` grammar.
- `return ".".join(f"\`{part}\`" for part in parts)` — Wraps each validated
  identifier component in SQL backticks and joins them with dots. Validation
  prevents embedded backticks or SQL syntax from entering this identifier.

## Settings model and defaults

- `class Settings(BaseSettings):` — Defines settings that Pydantic loads from
  environment variables and the configured env file.
- `model_config = SettingsConfigDict(env_file=".env", extra="ignore")` —
  Reads `.env` by default and ignores unrelated extra environment entries.
- `databricks_host: str` — Requires a Databricks workspace origin.
- `databricks_token: SecretStr | None = None` — Allows an optional PAT and
  keeps its value masked in normal Pydantic representations.
- `sql_warehouse_id: str = Field(min_length=1)` — Requires a nonempty
  warehouse identifier.
- `model_endpoint: str = Field(min_length=1)` — Requires a nonempty model
  service name.
- `catalog: str = "main"` — Defaults the configured catalog to `main`.
- `schema_name: str = "ai_agent"` — Defaults the configured schema to
  `ai_agent`.
- `allowed_tables: list[str] = Field(min_length=1)` — Requires at least one
  approved table name.
- `api_key: SecretStr` — Requires a secret application key separate from
  Databricks credentials.
- `mcp_server_url: str = Field(` — Declares the MCP endpoint setting with a
  computed default.
- `default_factory=lambda: (` — Creates the default at settings-instantiation
  time so the process port can be read then.
- `f"http://127.0.0.1:{...}/mcp/"` — Builds a local MCP URL using
  `DATABRICKS_APP_PORT`, falling back to port 8000.
- `)` — Closes the default factory expression.
- `)` — Closes the Pydantic field declaration.
- `mcp_databricks_auth: bool = False` — Disables additional Databricks SDK
  authentication for the MCP transport by default.
- `enable_pipeline_runs: bool = False` — Keeps the separate pipeline mutation
  endpoint disabled unless explicitly enabled.
- `allowed_pipeline_ids: list[str] = Field(default_factory=list)` — Creates a
  fresh empty pipeline allowlist by default.
- `request_timeout_seconds: float = Field(default=60, gt=0, le=300)` — Sets
  the workspace HTTP timeout to 60 seconds by default and caps it at 300.
- `sql_timeout_seconds: float = Field(default=120, gt=0, le=600)` — Sets the
  SQL statement polling deadline to 120 seconds and caps it at 600.
- `max_agent_steps: int = Field(default=8, ge=1, le=20)` — Limits model
  response rounds to a value from one through twenty.
- `max_tool_calls: int = Field(default=16, ge=1, le=40)` — Limits total
  executed model tool calls to a value from one through forty.
- `max_result_rows: int = Field(default=100, ge=1, le=1000)` — Bounds rows
  returned from SQL to at most one thousand.
- `max_tool_result_chars: int = Field(default=20000, ge=1000, le=100000)` —
  Bounds serialized tool output passed back into the model context.

## Field validators

- `@field_validator("databricks_host")` — Runs the next method after
  Pydantic parses the workspace-host field.
- `@classmethod` — Makes the validator callable by Pydantic without a
  `Settings` instance.
- `def validate_host(cls, value: str) -> str:` — Validates and normalizes the
  workspace origin.
- `parsed = urlparse(value)` — Splits the input into URL components.
- `if (` — Begins a set of invalid-origin checks.
- `parsed.scheme != "https"` — Rejects non-HTTPS workspace origins.
- `or not parsed.hostname` — Rejects a missing host.
- `or parsed.username` — Rejects user information embedded in the URL.
- `or parsed.password` — Rejects passwords embedded in the URL.
- `or parsed.path not in ("", "/")` — Rejects URLs that include a path rather
  than just the workspace origin.
- `or parsed.query` — Rejects query parameters.
- `or parsed.fragment` — Rejects URL fragments.
- `):` — Ends the invalid-origin condition.
- `raise ValueError(...)` — Produces a clear validation message for invalid
  `DATABRICKS_HOST` configuration.
- `return value.rstrip("/")` — Removes trailing slash characters so
  `httpx` base URL composition is consistent.
- `@field_validator("mcp_server_url")` — Validates the MCP server URL field.
- `@classmethod` — Makes this validator class-level.
- `def validate_mcp_url(...):` — Declares the MCP URL validation function.
- `parsed = urlparse(value)` — Parses the candidate MCP URL.
- `local = parsed.hostname in {...}` — Identifies the loopback hostnames
  where plain HTTP is allowed for local development.
- `if (` — Starts the rejection checks.
- `not parsed.hostname` — Rejects URLs with no host.
- `or parsed.username` — Rejects user information in the URL.
- `or parsed.password` — Rejects passwords embedded in the URL.
- `or parsed.fragment` — Rejects fragments.
- `or (parsed.scheme != "https" and not (...))` — Requires HTTPS except
  when the scheme is HTTP and the hostname is local loopback.
- `):` — Ends the condition.
- `raise ValueError(...)` — Reports the required MCP URL security rule.
- `return value` — Returns the validated URL unchanged.
- `@field_validator("api_key")` — Attaches validation to the application API
  key.
- `@classmethod` — Declares the validator at class scope.
- `def validate_key(cls, value: SecretStr) -> SecretStr:` — Receives the
  secret wrapper and returns it after checking its underlying length.
- `if len(value.get_secret_value()) < 32:` — Requires at least 32 characters.
- `raise ValueError(...)` — Rejects short application keys.
- `return value` — Preserves the secret wrapper when valid.
- `@field_validator("catalog", "schema_name")` — Applies one validator to
  both SQL identifier settings.
- `@classmethod` — Declares a class-level validator.
- `def validate_identifier(cls, value: str) -> str:` — Checks one
  catalog/schema name.
- `if not IDENTIFIER.fullmatch(value):` — Requires the entire string to match
  the simple identifier rule.
- `raise ValueError(...)` — Rejects unsafe or unsupported identifiers.
- `return value` — Preserves the valid name.
- `@field_validator("allowed_tables")` — Validates the complete table
  allowlist after parsing.
- `@classmethod` — Makes the table validator class-level.
- `def validate_tables(cls, values: list[str]) -> list[str]:` — Receives all
  allowed table strings.
- `for value in values:` — Checks each configured table.
- `qualified_table(value)` — Applies the three-part-name and quoting
  validation; the return value is not needed here.
- `return list(dict.fromkeys(values))` — Removes duplicates while preserving
  the original order.
- `@field_validator("allowed_pipeline_ids")` — Validates pipeline allowlist
  entries.
- `@classmethod` — Makes the validator class-level.
- `def validate_pipeline_ids(...):` — Receives the configured ID list.
- `if any(... for value in values):` — Detects any ID containing characters
  outside letters, digits, and hyphens.
- `raise ValueError(...)` — Rejects malformed pipeline identifiers.
- `return values` — Returns the validated list without reordering it.

## Cross-field validation

- `@model_validator(mode="after")` — Runs validation after individual fields
  have been parsed, allowing checks across multiple settings.
- `def validate_pipeline_config(self) -> "Settings":` — Checks related
  settings and returns the fully validated model.
- `if self.mcp_databricks_auth:` — Applies the following restriction only
  when Databricks auth is enabled for MCP requests.
- `hostname = urlparse(self.mcp_server_url).hostname or ""` — Extracts the
  MCP hostname and substitutes an empty string if it is absent.
- `if not hostname.endswith(".databricksapps.com"):` — Restricts this
  authentication mode to Databricks Apps hosts.
- `raise ValueError(...)` — Rejects using that auth mode with other MCP
  hosts.
- `if self.enable_pipeline_runs and not self.allowed_pipeline_ids:` —
  Requires an allowlist whenever pipeline mutation is enabled.
- `raise ValueError(...)` — Prevents enabling pipeline runs with no permitted
  pipeline IDs.
- `return self` — Returns the validated settings object for Pydantic.
