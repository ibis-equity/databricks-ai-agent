import json
import sys

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


async def test_stdio_tools_use_real_protocol(settings):
    environment = {
        "DATABRICKS_HOST": settings.databricks_host,
        "DATABRICKS_TOKEN": "test-token",
        "SQL_WAREHOUSE_ID": settings.sql_warehouse_id,
        "MODEL_ENDPOINT": settings.model_endpoint,
        "API_KEY": settings.api_key.get_secret_value(),
        "ALLOWED_TABLES": json.dumps(settings.allowed_tables),
    }
    code = (
        "import asyncio; from types import SimpleNamespace; "
        "import databricks_agent.databricks as d; "
        "d.Config = lambda **kwargs: SimpleNamespace("
        "authenticate=lambda: {'Authorization': 'Bearer test-token'}); "
        "from databricks_agent.mcp_server import main; asyncio.run(main())"
    )
    parameters = StdioServerParameters(command=sys.executable, args=["-c", code], env=environment)
    async with stdio_client(parameters) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()
            assert len((await session.list_tools()).tools) == 5
            result = await session.call_tool("list_tables", {})
            assert not result.isError
            assert result.structuredContent["tables"] == settings.allowed_tables
