import asyncio
import logging
import secrets
from contextlib import asynccontextmanager
from typing import Annotated

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from starlette.types import ASGIApp, Receive, Scope, Send

from databricks_agent.agent import Agent, AgentError, ChatRequest, ChatResponse
from databricks_agent.config import Settings
from databricks_agent.databricks import DatabricksClient, DatabricksError
from databricks_agent.tools import DataTools, create_mcp

logger = logging.getLogger(__name__)


class BearerAuth:
    def __init__(self, app: ASGIApp, owner: FastAPI):
        self.app = app
        self.owner = owner

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "http" and scope["path"] != "/health":
            configured = self.owner.state.settings.api_key.get_secret_value()
            headers = dict(scope.get("headers", []))
            supplied = headers.get(b"authorization", b"")
            expected = f"Bearer {configured}".encode()
            supplied_key = headers.get(b"x-api-key", b"")
            if not (
                secrets.compare_digest(supplied, expected)
                or secrets.compare_digest(supplied_key, configured.encode())
            ):
                response = JSONResponse(
                    {"detail": "Invalid or missing bearer token"},
                    status_code=401,
                    headers={"WWW-Authenticate": "Bearer"},
                )
                await response(scope, receive, send)
                return
        await self.app(scope, receive, send)


class PipelineRunRequest(BaseModel):
    confirm: bool = False


def create_app(settings: Settings | None = None, client: DatabricksClient | None = None) -> FastAPI:
    @asynccontextmanager
    async def lifespan(application: FastAPI):
        configured = settings or Settings()
        workspace = client or DatabricksClient(configured)
        tools = DataTools(configured, workspace)
        mcp = create_mcp(tools)
        application.state.settings = configured
        application.state.tools = tools
        application.state.agent = Agent(configured, workspace)
        application.state.slots = asyncio.Semaphore(8)
        mount = next(route for route in application.routes if route.name == "mcp")
        mount.app = mcp.streamable_http_app()
        try:
            async with mcp.session_manager.run():
                yield
        finally:
            await workspace.close()

    application = FastAPI(
        title="Databricks AI Agent",
        version="0.1.0",
        lifespan=lifespan,
        description="Governed lakehouse tools, MCP and tool-calling Databricks agent.",
    )
    application.add_middleware(BearerAuth, owner=application)
    application.mount("/mcp", FastAPI(), name="mcp")

    @application.exception_handler(DatabricksError)
    @application.exception_handler(AgentError)
    async def upstream_error(request: Request, exc: Exception):
        logger.error("Upstream failure at %s: %s", request.url.path, exc)
        return JSONResponse({"detail": "Upstream service failed"}, status_code=502)

    @application.exception_handler(TimeoutError)
    async def timed_out(request: Request, exc: TimeoutError):
        logger.warning("Request timed out at %s", request.url.path)
        return JSONResponse({"detail": "Request timed out"}, status_code=504)

    @application.get("/health")
    async def health():
        return {"status": "ok"}

    @application.get("/ready")
    async def ready(request: Request):
        # Check warehouse access as well as reachability, without running a query.
        from urllib.parse import quote

        warehouse = request.app.state.settings.sql_warehouse_id
        await request.app.state.tools.client.request(
            "GET", f"/api/2.0/sql/warehouses/{quote(warehouse, safe='')}"
        )
        return {"status": "ready"}

    @application.post("/chat", response_model=ChatResponse)
    async def chat(body: ChatRequest, request: Request):
        async with asyncio.timeout(300):
            async with request.app.state.slots:
                return await request.app.state.agent.run(body)

    @application.get("/tables")
    async def tables(request: Request):
        return await request.app.state.tools.list_tables()

    @application.get("/tables/{table}/preview")
    async def preview(
        table: str, request: Request, limit: Annotated[int, Field(ge=1, le=100)] = 10
    ):
        try:
            return await request.app.state.tools.preview_table(table, limit)
        except ValueError as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from exc

    @application.get("/pipelines/{pipeline_id}")
    async def pipeline_status(pipeline_id: str, request: Request):
        try:
            return await request.app.state.tools.pipeline_status(pipeline_id)
        except ValueError as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from exc

    @application.post("/pipelines/{pipeline_id}/runs", status_code=202)
    async def pipeline_run(pipeline_id: str, body: PipelineRunRequest, request: Request):
        if not body.confirm:
            raise HTTPException(status_code=400, detail="Explicit confirm=true is required")
        try:
            return await request.app.state.tools.start_pipeline(pipeline_id)
        except (PermissionError, ValueError) as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from exc

    return application


app = create_app()
