# `src/databricks_agent/tools.py`

**Purpose:** implements the application's permitted data operations and
publishes selected read-only operations as MCP tools. It is the layer where
table and pipeline allowlists are enforced before requests reach Databricks.

## Imports and `DataTools`

- `from datetime import date` — Types the inclusive start and end dates used
  by the sales-summary operation.
- `from typing import Annotated, Any` — Adds Pydantic validation metadata to
  tool arguments and types flexible response dictionaries.
- `from urllib.parse import quote` — Encodes pipeline IDs before embedding
  them in REST paths.
- `from mcp.server.fastmcp import FastMCP` — Imports the MCP server builder
  that turns Python handlers into discoverable tools.
- `from pydantic import Field` — Supplies bounds for the preview limit.
- `from databricks_agent.config import Settings, qualified_table` — Uses
  configuration allowlists and the validated SQL identifier helper.
- `from databricks_agent.databricks import DatabricksClient` — Delegates
  workspace HTTP and SQL execution to the shared client.
- `class DataTools:` — Groups the concrete data and pipeline operations.
- `def __init__(self, settings: Settings, client: DatabricksClient):` —
  Receives the application settings and shared Databricks client.
- `self.settings = settings` — Stores allowlists, schema names, and feature
  flags.
- `self.client = client` — Stores the workspace client used by each handler.

## Table access

- `def table(self, name: str) -> str:` — Validates one requested table and
  returns its SQL-quoted identifier.
- `if name not in self.settings.allowed_tables:` — Checks exact membership in
  the configured table allowlist.
- `raise ValueError(...)` — Rejects any table not explicitly approved.
- `return qualified_table(name)` — Validates the three-part identifier and
  quotes its components for SQL.
- `async def list_tables(self) -> dict[str, Any]:` — Defines the operation
  that reports configured table names.
- `return {"tables": self.settings.allowed_tables}` — Returns the allowlist;
  this is configuration data and does not verify each table exists live.
- `async def describe_table(self, table: str) -> dict[str, Any]:` — Defines
  schema inspection for an allowlisted table.
- `quoted = self.table(table)` — Enforces the allowlist and identifier
  validation before interpolating the name in SQL.
- `return await self.client.sql(f"DESCRIBE TABLE {quoted}")` — Runs a
  metadata-only description request and returns normalized SQL results.
- `async def preview_table(...):` — Defines a bounded row preview with a
  default limit of ten.
- `limit: Annotated[int, Field(ge=1, le=100)] = 10` — Gives MCP/Pydantic a
  parameter schema requiring the limit from one to one hundred.
- `if not 1 <= limit <= 100:` — Repeats the bound check in application code,
  protecting direct calls that bypass schema validation.
- `raise ValueError(...)` — Rejects out-of-range values explicitly.
- `quoted = self.table(table)` — Enforces table authorization before query
  construction.
- `return await self.client.sql(` — Executes the controlled preview query.
- `f"SELECT * FROM {quoted} LIMIT :limit",` — Interpolates only the
  validated table identifier and binds the row limit as a SQL parameter.
- `[{"name": "limit", ...}]` — Supplies the limit as a typed integer
  parameter rather than concatenating caller text into SQL.
- `)` — Completes the SQL call.

## Sales summary

- `async def sales_summary(self, start_date: date, end_date: date) -> dict[str, Any]:` —
  Defines the date-range business summary using typed date inputs.
- `if start_date > end_date:` — Rejects reversed date ranges.
- `raise ValueError(...)` — Returns a clear validation failure for that range.
- `table = self.table(f"...sales_gold")` — Builds the configured gold-table
  name and validates it against the allowlist before use.
- `return await self.client.sql(` — Executes the aggregate-ready query
  through the shared SQL client.
- `f"SELECT ... FROM {table} "` — Selects the expected daily, regional
  metrics from the validated gold table.
- `"WHERE order_date BETWEEN :start_date AND :end_date "` — Uses inclusive
  date bounds and named SQL parameters.
- `"ORDER BY order_date, region",` — Orders rows for stable, easy-to-read
  results.
- `[` — Begins the SQL parameter list.
- `{"name": "start_date", ...}` — Binds the start date as ISO text with an
  explicit SQL `DATE` type.
- `{"name": "end_date", ...}` — Binds the end date using the same typed
  approach.
- `],` — Completes the parameter list.
- `)` — Completes the SQL call.

## Configured permissions

- `async def show_permissions(self) -> dict[str, Any]:` — Defines a read-only
  operation for the configured catalog and schema; callers cannot supply
  arbitrary object names.
- ``catalog = f"`{self.settings.catalog}`"`` — Quotes the configured catalog
  identifier, which has already passed settings validation.
- ``schema = f"{catalog}.`{self.settings.schema_name}`"`` — Builds the quoted
  schema path from the same validated catalog and configured schema name.
- `await self.client.sql("SHOW GRANTS ON CATALOG ...")` — Retrieves grants for
  the configured catalog.
- `await self.client.sql("SHOW GRANTS ON SCHEMA ...")` — Retrieves grants for
  the configured schema.
- `return {...}` — Returns both query results with their catalog/schema names.
  The Databricks identity must be allowed to inspect those grants.

## Pipeline access

- `def pipeline(self, pipeline_id: str) -> str:` — Validates and URL-encodes
  one pipeline identifier.
- `if pipeline_id not in self.settings.allowed_pipeline_ids:` — Checks the
  exact pipeline allowlist before any pipeline request.
- `raise ValueError(...)` — Rejects unapproved pipeline IDs.
- `return quote(pipeline_id, safe="")` — Percent-encodes all characters that
  could otherwise alter the URL path.
- `async def pipeline_status(self, pipeline_id: str) -> dict[str, Any]:` —
  Defines read-only status lookup.
- `pipeline = await self.client.request(` — Calls the generic authenticated
  Databricks REST method.
- `"GET", f"/api/2.0/pipelines/{self.pipeline(pipeline_id)}"` — Uses GET and
  the validated, encoded ID to retrieve pipeline metadata.
- `)` — Completes the request.
- `return {` — Begins a deliberately limited response object.
- `"pipeline_id": pipeline_id,` — Returns the requested ID for correlation.
- `"state": pipeline.get("state"),` — Includes the current state when
  present.
- `"latest_updates": pipeline.get("latest_updates", []),` — Includes recent
  update metadata and defaults to an empty list when absent.
- `}` — Completes the status result.
- `async def start_pipeline(self, pipeline_id: str) -> dict[str, Any]:` —
  Defines a separate explicit mutation operation for the API, not an MCP
  model tool.
- `pipeline = self.pipeline(pipeline_id)` — Checks the allowlist and encodes
  the ID before any mutation request.
- `if not self.settings.enable_pipeline_runs:` — Checks the opt-in feature
  flag.
- `raise PermissionError(...)` — Fails closed when pipeline runs are
  disabled.
- `return await self.client.request(` — Sends the mutation only after both
  allowlist and feature-flag checks passed.
- `"POST", f"/api/2.0/pipelines/{pipeline}/updates", body=...` — Posts a
  pipeline update request and sets `full_refresh` false to request an
  incremental update.
- `)` — Completes the request.

## MCP server construction

- `def create_mcp(tools: DataTools) -> FastMCP:` — Builds and returns an MCP
  server from the supplied data handlers.
- `server = FastMCP(` — Constructs the FastMCP server.
- `"Databricks Lakehouse",` — Sets its display name.
- `stateless_http=True,` — Configures stateless behavior for HTTP sessions.
- `json_response=True,` — Uses JSON-formatted MCP responses.
- `streamable_http_path="/",` — Serves Streamable HTTP at the mounted
  application's root path.
- `)` — Completes server construction.
- `# Mutation is intentionally not exposed...` — Documents the important
  distinction that pipeline mutation is not registered as a model/MCP tool.
- `for handler, description in (` — Iterates over the explicitly selected
  operations and their human-readable descriptions.
- `(tools.list_tables, "..."),` — Registers the configured table-list
  operation.
- `(tools.describe_table, "..."),` — Registers table metadata inspection.
- `(tools.preview_table, "..."),` — Registers bounded table preview.
- `(tools.sales_summary, "..."),` — Registers the inclusive date-range
  sales summary.
- `(tools.show_permissions, "..."),` — Registers configured catalog/schema
  grant inspection.
- `(tools.pipeline_status, "..."),` — Registers read-only pipeline status.
- `):` — Closes the registration tuple and begins its body.
- `server.add_tool(` — Adds one handler to the MCP tool catalog.
- `handler,` — Supplies the Python callable MCP will execute.
- `description=description,` — Supplies the model/client-facing description
  used to understand the operation.
- `annotations={` — Adds protocol hints about the operation's behavior.
- `"readOnlyHint": True,` — Declares the operation read-only.
- `"destructiveHint": False,` — Declares that it is not destructive.
- `"openWorldHint": False,` — Declares that the tool does not act on an
  unrestricted external world.
- `},` — Completes the annotation object.
- `)` — Completes registration of the current handler.
- `return server` — Returns the configured MCP server.

## What to remember

All six MCP tools are reads. `show_permissions` is restricted to the configured
catalog and schema. `start_pipeline` exists for a separately
configured, explicitly confirmed API operation but is intentionally omitted
from the model's tool catalog.
