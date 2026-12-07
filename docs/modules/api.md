# `src/databricks_agent/api.py`

**Purpose:** constructs the FastAPI application, protects HTTP routes with the
application API key, initializes shared resources, and defines chat, data,
health, readiness, and optional pipeline routes.

## Imports and logger

- `import asyncio` — Provides the request timeout and concurrency semaphore.
- `import logging` — Provides server-side logging for upstream failures and
  timeouts.
- `import secrets` — Provides constant-time comparison for supplied
  credentials.
- `from contextlib import asynccontextmanager` — Allows the application
  lifespan to be written as an asynchronous context manager.
- `from typing import Annotated` — Supports attaching validation metadata to
  the typed preview-limit parameter.
- `from fastapi import FastAPI, HTTPException, Request` — Imports the app
  factory, explicit HTTP errors, and request object.
- `from fastapi.responses import JSONResponse` — Creates explicit JSON error
  responses from middleware and exception handlers.
- `from pydantic import BaseModel, Field` — Defines the pipeline-run request
  body and its validated fields.
- `from starlette.types import ASGIApp, Receive, Scope, Send` — Types the
  ASGI middleware interface.
- `from databricks_agent.agent import ...` — Imports the agent, its internal
  error type, and the chat request/response schemas.
- `from databricks_agent.config import Settings` — Imports validated
  application configuration.
- `from databricks_agent.databricks import ...` — Imports the workspace
  client and its normalized error type.
- `from databricks_agent.tools import DataTools, create_mcp` — Imports the
  governed tool collection and its MCP server factory.
- `logger = logging.getLogger(__name__)` — Creates a logger named for this
  module so operational messages can be filtered by module.

## `BearerAuth` middleware

- `class BearerAuth:` — Defines ASGI middleware that checks authentication
  before forwarding protected HTTP traffic.
- `def __init__(self, app: ASGIApp, owner: FastAPI):` — Receives the wrapped
  application and the FastAPI owner whose lifespan stores settings.
- `self.app = app` — Stores the downstream ASGI application.
- `self.owner = owner` — Stores access to the parent app state.
- `async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:` —
  Implements the ASGI callable interface for each connection.
- `if scope["type"] == "http" and scope["path"] != "/health":` — Applies the
  key check to HTTP requests other than the public health endpoint.
- `configured = ...get_secret_value()` — Retrieves the configured application
  key from Pydantic's secret wrapper for comparison.
- `headers = dict(scope.get("headers", []))` — Converts ASGI's byte-pair
  header list into a dictionary.
- `supplied = headers.get(b"authorization", b"")` — Reads the Authorization
  header as bytes, defaulting to empty when absent.
- `expected = ...encode()` — Builds the expected local Authorization-header
  value as bytes. The secret value is intentionally not repeated in this
  documentation.
- `supplied_key = headers.get(b"x-api-key", b"")` — Reads the alternate
  `X-API-Key` header as bytes.
- `if not (` — Requires at least one supported authentication form to match.
- `secrets.compare_digest(supplied, expected)` — Compares Authorization
  values in constant time to reduce timing-leak risk.
- `or secrets.compare_digest(supplied_key, configured.encode())` — Also
  permits the configured key in `X-API-Key`, using constant-time comparison.
- `):` — Ends the combined authorization condition.
- `response = JSONResponse(...)` — Creates a 401 JSON response for missing or
  invalid credentials.
- `{"detail": "Invalid or missing bearer token"},` — Provides a generic
  message that does not reveal which credential check failed.
- `status_code=401,` — Sets the HTTP status to Unauthorized.
- `headers={"WWW-Authenticate": "Bearer"},` — Advertises the supported
  Authorization scheme to HTTP clients.
- `)` — Completes response construction.
- `await response(scope, receive, send)` — Sends the error response through
  the ASGI interface.
- `return` — Stops middleware processing so the unauthenticated request does
  not reach the protected route.
- `await self.app(scope, receive, send)` — Forwards authenticated HTTP
  requests and non-HTTP ASGI scopes to the wrapped app.

## Request model and application lifespan

- `class PipelineRunRequest(BaseModel):` — Defines the request body accepted
  when the separate pipeline-run endpoint is called.
- `confirm: bool = False` — Defaults to not confirmed; callers must explicitly
  send true before a run can be attempted.
- `def create_app(settings: Settings | None = None, client: DatabricksClient | None = None) -> FastAPI:` —
  Creates an application, with optional settings/client injection for tests
  and controlled deployments.
- `@asynccontextmanager` — Marks the nested lifespan function as an
  asynchronous context manager used by FastAPI startup and shutdown.
- `async def lifespan(application: FastAPI):` — Defines startup and cleanup
  around the application's serving lifetime.
- `configured = settings or Settings()` — Uses injected settings or loads and
  validates settings from the environment and `.env`.
- `workspace = client or DatabricksClient(configured)` — Reuses an injected
  client or constructs one from the settings.
- `tools = DataTools(configured, workspace)` — Creates the governed data
  operations around the shared settings/client.
- `mcp = create_mcp(tools)` — Registers those operations on a new MCP server.
- `application.state.settings = configured` — Makes settings available to
  middleware and request handlers through app state.
- `application.state.tools = tools` — Shares the tool collection with routes.
- `application.state.agent = Agent(configured, workspace)` — Creates the chat
  orchestrator using the same client and settings.
- `application.state.slots = asyncio.Semaphore(8)` — Limits simultaneous chat
  operations to eight within this process.
- `mount = next(route ... if route.name == "mcp")` — Finds the placeholder
  `/mcp` mount by its registered name.
- `mount.app = mcp.streamable_http_app()` — Replaces the placeholder with the
  actual Streamable HTTP MCP application.
- `try:` — Begins resource cleanup protection.
- `async with mcp.session_manager.run():` — Starts the MCP server's session
  manager for the application lifetime.
- `yield` — Signals that startup is complete and allows FastAPI to serve
  requests until shutdown begins.
- `finally:` — Guarantees cleanup whether the app exits normally or due to an
  error.
- `await workspace.close()` — Closes the shared HTTP client and releases its
  network resources.

## FastAPI setup and error mapping

- `application = FastAPI(` — Constructs the actual API application.
- `title=...` — Sets the human-readable API title used by schema/docs pages.
- `version=...` — Publishes the application version in OpenAPI metadata.
- `lifespan=lifespan,` — Connects the resource lifecycle defined above to
  FastAPI startup and shutdown.
- `description=...` — Describes the API's purpose in generated API metadata.
- `)` — Completes FastAPI construction.
- `application.add_middleware(BearerAuth, owner=application)` — Adds the API
  key middleware and provides access to app state.
- `application.mount("/mcp", FastAPI(), name="mcp")` — Creates the named
  placeholder route that lifespan later replaces with the MCP ASGI app.
- `@application.exception_handler(DatabricksError)` — Registers a handler for
  normalized workspace-client failures.
- `@application.exception_handler(AgentError)` — Also routes agent-level
  failures to the same handler.
- `async def upstream_error(request: Request, exc: Exception):` — Defines
  the shared handler; the arguments provide request context and exception.
- `logger.error(...)` — Logs the route and internal error for operators.
- `return JSONResponse(...)` — Returns a generic 502 so private upstream
  details are not sent to the caller.
- `@application.exception_handler(TimeoutError)` — Registers a separate
  handler for timeouts.
- `async def timed_out(...):` — Defines the timeout handler.
- `logger.warning(...)` — Records which path timed out without exposing
  internal request data.
- `return JSONResponse(...)` — Returns a generic 504 timeout response.

## HTTP routes

- `@application.get("/health")` — Registers the public process-health route.
- `async def health():` — Defines its asynchronous handler.
- `return {"status": "ok"}` — Returns a lightweight indication that the
  application process responds; it does not prove workspace access.
- `@application.get("/ready")` — Registers the authenticated readiness route.
- `async def ready(request: Request):` — Receives app state through the
  request to test workspace metadata access.
- `from urllib.parse import quote` — Imports URL encoding locally because only
  this route needs it.
- `warehouse = ...sql_warehouse_id` — Reads the configured warehouse ID.
- `await ...request("GET", ...)` — Calls the Databricks warehouse metadata
  endpoint after percent-encoding the ID.
- `return {"status": "ready"}` — Reports readiness only after the request
  succeeds; it does not test model inference or table queries.
- `@application.post("/chat", response_model=ChatResponse)` — Registers the
  chat endpoint and validates its response against `ChatResponse`.
- `async def chat(body: ChatRequest, request: Request):` — Accepts a validated
  chat body and access to app state.
- `async with asyncio.timeout(300):` — Caps one chat request at five minutes.
- `async with request.app.state.slots:` — Acquires one of the eight
  concurrency slots and releases it on exit.
- `return await request.app.state.agent.run(body)` — Runs the agent and
  returns its validated answer/trace.
- `@application.get("/tables")` — Registers table-listing route.
- `async def tables(request: Request):` — Receives the request to access the
  shared tool collection.
- `return await request.app.state.tools.list_tables()` — Returns only the
  configured allowlist, not a live catalog-wide enumeration.
- `@application.get("/tables/{table}/preview")` — Registers a bounded table
  preview route with a path parameter.
- `async def preview(...):` — Accepts the table path value, request context,
  and query-limit parameter.
- `limit: Annotated[int, Field(ge=1, le=100)] = 10` — Defaults to ten rows
  and validates values from one to one hundred.
- `try:` — Begins conversion of validation/permission failures into HTTP
  errors.
- `return await ...preview_table(table, limit)` — Delegates the controlled
  preview to `DataTools`.
- `except ValueError as exc:` — Catches a disallowed table or invalid tool
  argument.
- `raise HTTPException(status_code=403, ...) from exc` — Returns 403 while
  preserving the original exception as the cause for internal debugging.
- `@application.get("/pipelines/{pipeline_id}")` — Registers pipeline status
  lookup.
- `async def pipeline_status(...):` — Accepts a pipeline identifier and
  request state.
- `try:` — Starts controlled error translation.
- `return await ...pipeline_status(pipeline_id)` — Delegates the allowlisted
  read to `DataTools`.
- `except ValueError as exc:` — Catches an ID that is not allowlisted.
- `raise HTTPException(status_code=403, ...) from exc` — Sends a Forbidden
  response for an unapproved pipeline ID.
- `@application.post("/pipelines/{pipeline_id}/runs", status_code=202)` —
  Registers the explicit pipeline-run operation and its accepted status.
- `async def pipeline_run(...):` — Receives the pipeline ID, request body,
  and app state.
- `if not body.confirm:` — Requires the caller to opt in explicitly.
- `raise HTTPException(status_code=400, ...)` — Returns Bad Request when
  confirmation is missing.
- `try:` — Begins translation of permission and allowlist failures.
- `return await ...start_pipeline(pipeline_id)` — Delegates a permitted run
  request to the tool layer.
- `except (PermissionError, ValueError) as exc:` — Handles disabled runs and
  disallowed pipeline IDs.
- `raise HTTPException(status_code=403, ...) from exc` — Converts those
  failures into a Forbidden response.
- `return application` — Returns the fully configured FastAPI instance.
- `app = create_app()` — Creates the module-level ASGI application used by
  Uvicorn and other ASGI servers.

## What to remember

The `/health` endpoint is public and shallow; other HTTP routes require the
application key. Databricks access uses the separate workspace identity.
Pipeline runs are a distinct, explicitly confirmed endpoint and are not an
agent/MCP tool.
