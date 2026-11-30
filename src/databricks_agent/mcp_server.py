import asyncio

from databricks_agent.config import Settings
from databricks_agent.databricks import DatabricksClient
from databricks_agent.tools import DataTools, create_mcp


async def main() -> None:
    settings = Settings()
    client = DatabricksClient(settings)
    try:
        await create_mcp(DataTools(settings, client)).run_stdio_async()
    finally:
        await client.close()


if __name__ == "__main__":
    asyncio.run(main())
