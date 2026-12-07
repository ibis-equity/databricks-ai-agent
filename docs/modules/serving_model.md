# `src/databricks_agent/serving_model.py`

**Purpose:** adapts the project's existing agent to the MLflow
`ResponsesAgent` interface so the same orchestration can run behind a
Databricks Model Serving endpoint.

## Imports and module docstring

- `"""MLflow models-from-code entry point..."""` — Documents that this file
  is intended for MLflow models-from-code packaging and depends on the
  optional serving extra.
- `import asyncio` — Provides a synchronous bridge into the async agent and
  applies an overall timeout.
- `from typing import Any` — Types the intermediate message dictionaries
  built from response input objects.
- `import mlflow` — Provides MLflow's model-registration helper.
- `from mlflow.pyfunc import ResponsesAgent` — Imports the base class required
  for the MLflow Responses API interface.
- `from mlflow.types.responses import ...` — Imports the request and response
  schema types used by the serving interface.
- `from databricks_agent.agent import Agent, ChatRequest, Message` — Reuses
  the existing agent orchestration and validated chat models.
- `from databricks_agent.config import Settings` — Loads the same settings
  used by the API deployment.
- `from databricks_agent.databricks import DatabricksClient` — Creates the
  same workspace client used by the local app.

## `LakehouseResponsesAgent.predict`

- `class LakehouseResponsesAgent(ResponsesAgent):` — Defines the
  serving-compatible adapter by subclassing MLflow's response-agent base.
- `def predict(self, request: ResponsesAgentRequest) -> ResponsesAgentResponse:` —
  Implements MLflow's synchronous prediction interface.
- `messages: list[Message] = []` — Creates a list of validated chat messages
  from the incoming response-format input.
- `for item in request.input:` — Iterates through each input item supplied by
  the caller.
- `raw: dict[str, Any] = item.model_dump(exclude_none=True)` — Converts the
  typed input item into a dictionary and removes null-valued fields.
- `role = raw.get("role")` — Reads the message role.
- `if role not in {"user", "assistant"}:` — Restricts accepted roles to the
  chat history roles supported by `Message`.
- `raise ValueError(...)` — Rejects system, tool, or other unsupported roles.
- `content = raw.get("content")` — Reads the content, which may be text or
  structured response-format parts.
- `if isinstance(content, list):` — Handles the structured content form
  separately from a plain string.
- `pieces: list[str] = []` — Collects the supported text segments.
- `for part in content:` — Processes each structured content part.
- `if part.get("type") not in {...}:` — Allows only known text block types.
- `raise ValueError(...)` — Rejects image, audio, or other non-text content
  rather than silently discarding it.
- `pieces.append(part["text"])` — Adds the text value from each supported
  part.
- `content = "\n".join(pieces)` — Combines multiple text parts with newline
  separators.
- `messages.append(Message(role=role, content=content))` — Validates and
  appends the normalized message.
- `if not messages or messages[-1].role != "user":` — Requires at least one
  message and requires the final item to be the current user request.
- `raise ValueError(...)` — Rejects empty inputs or conversations ending with
  an assistant message.
- `chat = ChatRequest(message=..., history=...)` — Translates the final user
  message and preceding messages into the core agent's request model.
- `response = asyncio.run(self._run(chat))` — Runs the async agent from the
  synchronous MLflow prediction method.
- `return ResponsesAgentResponse(` — Begins creation of the MLflow response
  object.
- `output=[self.create_text_output_item(...)]` — Formats the answer as a
  standard text output item and assigns it a stable item ID.
- `custom_outputs={"tool_calls": ...}` — Includes the compact tool trace as
  custom response metadata.
- `)` — Completes and returns the serving response.

## Async serving execution

- `async def _run(self, request: ChatRequest):` — Defines the private async
  helper that owns settings, client, timeout, and cleanup.
- `settings = Settings()` — Loads validated runtime configuration.
- `client = DatabricksClient(settings)` — Creates the authenticated workspace
  client.
- `try:` — Ensures cleanup after either success or failure.
- `async with asyncio.timeout(300):` — Caps one serving request at five
  minutes.
- `return await Agent(settings, client).run(request)` — Creates the core
  agent and returns its chat response.
- `finally:` — Runs regardless of the preceding result.
- `await client.close()` — Releases HTTP resources before prediction exits.

## Model registration

- `mlflow.models.set_model(LakehouseResponsesAgent())` — Registers an instance
  as the model object that MLflow's models-from-code workflow should package
  and serve.

## What to remember

This file is an adapter, not a second agent implementation. It translates
MLflow response inputs into `ChatRequest`, calls the shared `Agent`, and maps
the answer and tool trace back into the MLflow response format.
