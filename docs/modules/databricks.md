# `src/databricks_agent/databricks.py`

**Purpose:** wraps authenticated HTTP requests to Databricks, invokes the
configured chat model, submits SQL statements, polls their state, cancels
unfinished work when needed, and validates returned data shapes.

## Imports and client error

- `import asyncio` — Supports nonblocking authentication, polling, timeout
  scopes, and cancellation handling.
- `import logging` — Records cleanup failures when a SQL statement cannot be
  cancelled.
- `import time` — Measures the overall SQL deadline using a monotonic clock.
- `from typing import Any` — Types protocol payloads with externally defined
  value shapes.
- `from urllib.parse import quote` — URL-encodes a statement ID before
  embedding it in a REST path.
- `import httpx` — Provides the asynchronous HTTP client, transport types,
  and HTTP exception classes.
- `from databricks.sdk.core import Config` — Uses the Databricks SDK
  configuration object for supported workspace authentication.
- `from databricks_agent.config import Settings` — Supplies validated
  workspace, endpoint, timeout, and SQL settings.
- `logger = logging.getLogger(__name__)` — Creates this module's logger.
- `class DatabricksError(RuntimeError):` — Defines a safe application error
  for workspace communication or response-shape failures.
- `"""A workspace request failed; details are kept out of public responses."""` —
  Documents the intent to avoid returning private upstream details through
  public API responses.

## HTTP client lifecycle and generic request

- `class DatabricksClient:` — Groups workspace authentication and HTTP
  operations behind one client.
- `def __init__(self, settings: Settings, transport: ... = None):` —
  Receives settings and optionally an injected HTTPX transport, useful for
  tests.
- `self.settings = settings` — Retains model, warehouse, timeout, and
  credential configuration.
- `self.auth = Config(` — Builds the Databricks SDK auth configuration.
- `host=settings.databricks_host,` — Binds authentication to the configured
  workspace.
- `token=(` — Begins the optional PAT argument.
- `settings.databricks_token.get_secret_value() if ... else None` — Reveals
  the token only to the SDK when configured; otherwise allows SDK-supported
  unified authentication.
- `),` — Closes the optional token expression.
- `)` — Finishes SDK configuration.
- `self.http = httpx.AsyncClient(` — Creates the reusable asynchronous HTTP
  client.
- `base_url=settings.databricks_host,` — Makes relative REST paths target the
  configured workspace.
- `timeout=settings.request_timeout_seconds,` — Applies the configured
  per-request timeout.
- `transport=transport,` — Uses the injected transport when provided, such as
  an in-memory test transport.
- `follow_redirects=False,` — Refuses to automatically follow redirects,
  which could otherwise change where authenticated requests go.
- `)` — Completes HTTPX client construction.
- `async def close(self) -> None:` — Defines asynchronous resource cleanup.
- `await self.http.aclose()` — Closes open connections owned by HTTPX.
- `async def request(...):` — Defines the common request method and accepts
  an optional JSON object body.
- `try:` — Begins handling HTTP and JSON parsing errors.
- `headers = await asyncio.to_thread(self.auth.authenticate)` — Obtains
  current auth headers by running synchronous SDK code in a worker thread.
- `response = await self.http.request(...)` — Sends the HTTP request with
  method, relative path, auth headers, and optional JSON body.
- `response.raise_for_status()` — Turns non-2xx HTTP status codes into
  `httpx.HTTPError` exceptions.
- `data = response.json()` — Parses the response body as JSON.
- `except (httpx.HTTPError, ValueError) as exc:` — Catches request/status
  errors and JSON decoding errors.
- `raise DatabricksError(...) from exc` — Wraps those lower-level errors in a
  safe typed exception while preserving the original cause for internal
  debugging.
- `if not isinstance(data, dict):` — Requires the API response to be a JSON
  object, matching the client contract.
- `raise DatabricksError(...)` — Rejects unexpected top-level JSON types.
- `return data` — Returns the validated object to the higher-level operation.

## Chat-completions request

- `async def chat(self, messages..., tools...) -> dict[str, Any]:` — Sends the
  current conversation and permitted function schemas to the configured model
  endpoint.
- `response = await self.request(` — Uses the shared authenticated request
  path.
- `"POST",` — Selects an HTTP POST.
- `"/ai-gateway/mlflow/v1/chat/completions",` — Targets the Unity Gateway
  chat-completions route.
- `body={` — Begins the JSON request payload.
- `"model": self.settings.model_endpoint,` — Selects the configured model
  service.
- `"messages": messages,` — Sends system instructions, history, user input,
  and any prior tool exchanges.
- `"tools": tools,` — Advertises only the tool definitions provided by the
  agent.
- `"tool_choice": "auto",` — Lets the model decide whether to answer directly
  or call a tool.
- `"max_tokens": 2048,` — Caps generated output tokens for each model call.
- `"temperature": 0.1,` — Requests lower sampling variability, without
  guaranteeing deterministic or correct answers.
- `},` — Closes the body dictionary.
- `)` — Completes the HTTP request.
- `try:` — Begins extraction of the expected message structure.
- `message = response["choices"][0]["message"]` — Reads the first
  chat-completions choice's assistant message.
- `except (KeyError, IndexError, TypeError) as exc:` — Catches absent keys,
  empty choices, or incompatible response types.
- `raise DatabricksError(...) from exc` — Converts malformed model responses
  to the client's safe error type.
- `if not isinstance(message, dict) or message.get("role") != "assistant":` —
  Requires a dictionary explicitly marked as an assistant message.
- `raise DatabricksError(...)` — Rejects a response that has the wrong
  shape or role.
- `return message` — Returns the validated assistant message for the agent
  loop.

## SQL statement submission and polling

- `async def sql(...):` — Runs a SQL statement and returns validated columns,
  rows, truncation status, and statement ID.
- `result = await self.request(` — Submits the statement through the
  authenticated shared request method.
- `"POST",` — Uses POST for SQL execution.
- `"/api/2.0/sql/statements",` — Targets the Databricks SQL Statement
  Execution API.
- `body={` — Starts the SQL execution payload.
- `"warehouse_id": self.settings.sql_warehouse_id,` — Selects the configured
  SQL warehouse.
- `"statement": statement,` — Supplies SQL produced by the controlled tool
  layer.
- `"parameters": parameters or [],` — Sends bound parameter values or an
  empty list, avoiding interpolation of caller-supplied values.
- `"wait_timeout": "10s",` — Asks the API to wait up to ten seconds on the
  initial submission.
- `"on_wait_timeout": "CONTINUE",` — Requests asynchronous continuation if
  the statement is still running.
- `"disposition": "INLINE",` — Requests result data inline where supported.
- `"format": "JSON_ARRAY",` — Requests rows in JSON-array format.
- `"row_limit": self.settings.max_result_rows,` — Applies the configured
  maximum row count.
- `"byte_limit": 100000,` — Caps response bytes at 100,000.
- `},` — Closes the payload.
- `)` — Completes statement submission.
- `statement_id = result.get("statement_id")` — Extracts the server-generated
  identifier used for polling and cancellation.
- `if not isinstance(statement_id, str):` — Requires a string statement ID.
- `raise DatabricksError(...)` — Fails clearly if the submission response
  omitted that ID.
- `path = f"/api/2.0/sql/statements/{quote(...)}"` — Builds the poll path and
  URL-encodes the statement ID as a single path component.
- `deadline = time.monotonic() + ...` — Computes the overall polling deadline
  from the configured SQL timeout using monotonic time.
- `try:` — Begins the polling loop and its cancellation-on-error behavior.
- `while result.get("status", {}).get("state") in {"PENDING", "RUNNING"}:` —
  Continues polling only while the server reports an active state.
- `remaining = deadline - time.monotonic()` — Calculates time left without
  being affected by system clock adjustments.
- `if remaining <= 0:` — Detects expiration of the overall SQL deadline.
- `raise TimeoutError(...)` — Stops waiting with a typed timeout.
- `await asyncio.sleep(min(0.5, remaining))` — Waits at most half a second
  between polls and never sleeps beyond the remaining deadline.
- `async with asyncio.timeout(max(0.01, deadline - time.monotonic())):` —
  Bounds each poll request by the remaining total time, with a small positive
  minimum.
- `result = await self.request("GET", path)` — Fetches the statement's latest
  status and result information.
- `except (TimeoutError, asyncio.CancelledError, DatabricksError):` — Handles
  timeout, caller cancellation, or a failed poll so the remote statement is
  not left running unnecessarily.
- `try:` — Begins best-effort cancellation.
- `await asyncio.shield(self.request(...cancel...))` — Requests cancellation
  while shielding that cleanup call from the caller's cancellation state.
- `except DatabricksError:` — Catches failure of the cancellation request
  itself.
- `logger.exception(...)` — Logs the cancellation failure with traceback and
  statement ID for operators.
- `raise` — Re-raises the original timeout, cancellation, or request failure.
- `if result.get("status", {}).get("state") != "SUCCEEDED":` — Requires a
  terminal successful state after polling.
- `raise DatabricksError(...)` — Treats every other terminal state as a SQL
  failure.

## SQL response validation

- `try:` — Begins validation and extraction of the returned schema and rows.
- `manifest = result["manifest"]` — Requires the result manifest.
- `columns = manifest["schema"]["columns"]` — Reads declared column metadata.
- `chunk = result.get("result", {})` — Reads the inline result chunk, using
  an empty object when absent.
- `rows = chunk.get("data_array")` — Reads the row array if present.
- `if rows is None and manifest.get("total_row_count") == 0:` — Handles the
  API's valid zero-row response that may omit `data_array`.
- `rows = []` — Normalizes that empty result to an empty list.
- `if (` — Begins structural checks for schema and rows.
- `not isinstance(columns, list)` — Requires a list of column definitions.
- `or not all(isinstance(column.get("name"), str) ...):` — Requires every
  column definition to expose a string name.
- `or not isinstance(rows, list)` — Requires the row payload to be a list.
- `or not all(isinstance(row, list) and len(row) == len(columns) ...):` —
  Requires each row to be a list with exactly one value per column.
- `):` — Ends the shape condition.
- `raise ValueError(...)` — Creates an internal validation error for
  malformed SQL output.
- `except (...) as exc:` — Catches missing keys, wrong object types, attribute
  errors, and the explicit shape error.
- `raise DatabricksError(...) from exc` — Exposes a safe normalized error to
  callers while retaining the cause internally.
- `return {` — Starts the normalized result dictionary.
- `"columns": [column["name"] for column in columns],` — Returns column names
  in the same order as the SQL result.
- `"rows": rows,` — Returns validated rows.
- `"truncated": bool(...),` — Reports true if the manifest says the result
  was truncated or if additional chunks remain.
- `"statement_id": statement_id,` — Includes the statement identifier for
  diagnostic correlation.
- `}` — Completes and returns the result object.

## What to remember

This module handles transport and response validation, not authorization
policy for table names. SQL construction and allowlists live in `tools.py`;
the Databricks identity still needs the required workspace permissions.
