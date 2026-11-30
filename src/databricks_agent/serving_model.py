"""MLflow models-from-code entry point; install the serving extra to use this module."""

import asyncio
from typing import Any

import mlflow
from mlflow.pyfunc import ResponsesAgent
from mlflow.types.responses import ResponsesAgentRequest, ResponsesAgentResponse

from databricks_agent.agent import Agent, ChatRequest, Message
from databricks_agent.config import Settings
from databricks_agent.databricks import DatabricksClient


class LakehouseResponsesAgent(ResponsesAgent):
    def predict(self, request: ResponsesAgentRequest) -> ResponsesAgentResponse:
        messages: list[Message] = []
        for item in request.input:
            raw: dict[str, Any] = item.model_dump(exclude_none=True)
            role = raw.get("role")
            if role not in {"user", "assistant"}:
                raise ValueError("Only user and assistant messages are supported")
            content = raw.get("content")
            if isinstance(content, list):
                pieces: list[str] = []
                for part in content:
                    if part.get("type") not in {"input_text", "output_text", "text"}:
                        raise ValueError("Only text input is supported")
                    pieces.append(part["text"])
                content = "\n".join(pieces)
            messages.append(Message(role=role, content=content))
        if not messages or messages[-1].role != "user":
            raise ValueError("Input must end with a user message")
        chat = ChatRequest(message=messages[-1].content, history=messages[:-1])
        response = asyncio.run(self._run(chat))
        return ResponsesAgentResponse(
            output=[self.create_text_output_item(text=response.answer, id="answer")],
            custom_outputs={"tool_calls": [trace.model_dump() for trace in response.tool_calls]},
        )

    async def _run(self, request: ChatRequest):
        settings = Settings()
        client = DatabricksClient(settings)
        try:
            async with asyncio.timeout(300):
                return await Agent(settings, client).run(request)
        finally:
            await client.close()


mlflow.models.set_model(LakehouseResponsesAgent())
