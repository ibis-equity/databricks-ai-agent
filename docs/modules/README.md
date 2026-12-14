# Python module explanations

These pages explain every nonblank source line in `src/databricks_agent` and
selected pipeline files. Explanations are kept here so production code remains
uncluttered; they describe the source rather than changing it. Each page follows
the source file from top to bottom and explains the role of each statement in context.

| Module | Responsibility |
|---|---|
| [`__init__.py`](__init__.md) | Package identity |
| [`agent.py`](agent.md) ([study guide](agent.html)) | Chat request models and tool-calling loop |
| [`api.py`](api.md) ([study guide](api.html)) | FastAPI application, authentication, and HTTP routes |
| [`config.py`](config.md) ([study guide](config.html)) | Environment-backed settings and validation |
| [`databricks.py`](databricks.md) ([study guide](databricks.html)) | Authenticated workspace, model, and SQL requests |
| [`mcp_server.py`](mcp_server.md) ([study guide](mcp_server.html)) | Standalone stdio MCP server entry point |
| [`serving_model.py`](serving_model.md) ([study guide](serving_model.html)) | MLflow ResponsesAgent adapter |
| [`tools.py`](tools.md) ([study guide](tools.html)) | Governed data operations and MCP tool registration |
| [`pipelines/sales.py`](sales_pipeline.md) ([study guide](sales_pipeline.html)) | Auto Loader ingestion, quality expectations, deduplication, and sales aggregates |

## How to read the annotations

Each nonblank source line is identified by its line number and explained.
Blank lines are omitted because they are formatting only. Some long expressions
span multiple source lines; each part is explained separately so the control
flow and data passed between functions are clear.

## High-level request flow

1. `api.py` validates and authenticates an HTTP request, then invokes `Agent`.
2. `agent.py` opens an MCP session, discovers the allowed tools, and sends the
   user question plus those tool definitions to the configured model endpoint.
3. If the model requests a tool, `tools.py` validates the request and delegates
   permitted reads to `DatabricksClient` in `databricks.py`.
4. `agent.py` returns the tool result to the model and eventually returns a
   final answer plus a compact tool-call trace.
5. `mcp_server.py` exposes the same data tools over stdio when an external MCP
   host launches the process. `serving_model.py` adapts the same agent to the
   MLflow ResponsesAgent interface.

The model is not given arbitrary SQL access. Tool allowlists, parameterized
values, request bounds, and the Databricks identity's permissions all
contribute to the access boundary.
