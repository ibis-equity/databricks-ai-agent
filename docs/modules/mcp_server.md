# `src/databricks_agent/mcp_server.py`

**Purpose:** provides a standalone MCP server process over stdio. An MCP host
can launch this module as a subprocess and exchange protocol messages through
standard input/output.

## Imports

- `import asyncio` — Runs the asynchronous server entry point from the normal
  synchronous Python module entry point.
- `from databricks_agent.config import Settings` — Loads the shared application
  configuration.
- `from databricks_agent.databricks import DatabricksClient` — Creates the
  authenticated client used by the tools.
- `from databricks_agent.tools import DataTools, create_mcp` — Builds the
  governed operations and registers them with an MCP server.

## `main`

- `async def main() -> None:` — Declares the asynchronous program lifecycle.
- `settings = Settings()` — Loads and validates settings from environment and
  `.env`.
- `client = DatabricksClient(settings)` — Creates the workspace HTTP/auth
  client.
- `try:` — Protects client cleanup around server operation.
- `await create_mcp(DataTools(settings, client)).run_stdio_async()` — Creates
  the data tools, registers them with MCP, and runs the stdio transport until
  the MCP host closes the session.
- `finally:` — Ensures cleanup also occurs if the server exits with an
  exception or cancellation.
- `await client.close()` — Closes the asynchronous HTTP client.

## Module entry point

- `if __name__ == "__main__":` — Runs the following code only when this file
  is executed as a script/module, not when imported.
- `asyncio.run(main())` — Creates and runs an asyncio event loop for the
  asynchronous server lifecycle.

## What to remember

This process is a protocol endpoint, not an interactive chat terminal. The
FastAPI application uses the same tools over Streamable HTTP; this module is
for MCP hosts that launch a local stdio process.
