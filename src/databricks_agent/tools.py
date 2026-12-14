from datetime import date
from typing import Annotated, Any
from urllib.parse import quote

from mcp.server.fastmcp import FastMCP
from pydantic import Field

from databricks_agent.config import Settings, qualified_table
from databricks_agent.databricks import DatabricksClient


class DataTools:
    def __init__(self, settings: Settings, client: DatabricksClient):
        self.settings = settings
        self.client = client

    def table(self, name: str) -> str:
        if name not in self.settings.allowed_tables:
            raise ValueError("Table is not in the configured allowlist")
        return qualified_table(name)

    async def list_tables(self) -> dict[str, Any]:
        return {"tables": self.settings.allowed_tables}

    async def describe_table(self, table: str) -> dict[str, Any]:
        quoted = self.table(table)
        return await self.client.sql(f"DESCRIBE TABLE {quoted}")

    async def preview_table(
        self, table: str, limit: Annotated[int, Field(ge=1, le=100)] = 10
    ) -> dict[str, Any]:
        if not 1 <= limit <= 100:
            raise ValueError("Limit must be between 1 and 100")
        quoted = self.table(table)
        return await self.client.sql(
            f"SELECT * FROM {quoted} LIMIT :limit",
            [{"name": "limit", "value": str(limit), "type": "INT"}],
        )

    async def sales_summary(self, start_date: date, end_date: date) -> dict[str, Any]:
        if start_date > end_date:
            raise ValueError("start_date must not be after end_date")
        table = self.table(f"{self.settings.catalog}.{self.settings.schema_name}.sales_gold")
        return await self.client.sql(
            f"SELECT order_date, region, order_count, revenue FROM {table} "
            "WHERE order_date BETWEEN :start_date AND :end_date "
            "ORDER BY order_date, region",
            [
                {"name": "start_date", "value": start_date.isoformat(), "type": "DATE"},
                {"name": "end_date", "value": end_date.isoformat(), "type": "DATE"},
            ],
        )

    async def show_permissions(self) -> dict[str, Any]:
        catalog = f"`{self.settings.catalog}`"
        schema = f"{catalog}.`{self.settings.schema_name}`"
        return {
            "catalog": self.settings.catalog,
            "catalog_grants": await self.client.sql(
                f"SHOW GRANTS ON CATALOG {catalog}"
            ),
            "schema": f"{self.settings.catalog}.{self.settings.schema_name}",
            "schema_grants": await self.client.sql(
                f"SHOW GRANTS ON SCHEMA {schema}"
            ),
        }

    def pipeline(self, pipeline_id: str) -> str:
        if pipeline_id not in self.settings.allowed_pipeline_ids:
            raise ValueError("Pipeline is not in the configured allowlist")
        return quote(pipeline_id, safe="")

    async def pipeline_status(self, pipeline_id: str) -> dict[str, Any]:
        pipeline = await self.client.request(
            "GET", f"/api/2.0/pipelines/{self.pipeline(pipeline_id)}"
        )
        return {
            "pipeline_id": pipeline_id,
            "state": pipeline.get("state"),
            "latest_updates": pipeline.get("latest_updates", []),
        }

    async def start_pipeline(self, pipeline_id: str) -> dict[str, Any]:
        pipeline = self.pipeline(pipeline_id)
        if not self.settings.enable_pipeline_runs:
            raise PermissionError("Pipeline runs are disabled")
        return await self.client.request(
            "POST", f"/api/2.0/pipelines/{pipeline}/updates", body={"full_refresh": False}
        )


def create_mcp(tools: DataTools) -> FastMCP:
    server = FastMCP(
        "Databricks Lakehouse",
        stateless_http=True,
        json_response=True,
        streamable_http_path="/",
    )
    # Mutation is intentionally not exposed to the model or MCP clients.
    for handler, description in (
        (tools.list_tables, "List the explicitly permitted Unity Catalog tables."),
        (tools.describe_table, "Describe columns of an allowlisted Unity Catalog table."),
        (tools.preview_table, "Read a bounded preview from an allowlisted table."),
        (tools.sales_summary, "Read daily sales by region for an inclusive date range."),
        (
            tools.show_permissions,
            "Show grants on the configured Unity Catalog catalog and schema only.",
        ),
        (tools.pipeline_status, "Read status of an allowlisted Lakeflow pipeline."),
    ):
        server.add_tool(
            handler,
            description=description,
            annotations={
                "readOnlyHint": True,
                "destructiveHint": False,
                "openWorldHint": False,
            },
        )
    return server
