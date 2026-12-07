import json
import socket
import threading
import time

import httpx
import pytest
import uvicorn
from mcp import ClientSession
from mcp.client.streamable_http import streamablehttp_client

from databricks_agent.api import create_app
from databricks_agent.databricks import DatabricksClient


@pytest.fixture
def live_server(settings):
    listener = socket.socket()
    listener.bind(("127.0.0.1", 0))
    port = listener.getsockname()[1]
    base_url = f"http://127.0.0.1:{port}"
    settings.mcp_server_url = f"{base_url}/mcp/"
    requests = []
    model_names = []

    def workspace_response(request):
        requests.append(request.url.path)
        if request.url.path.endswith("/chat/completions"):
            model_request = json.loads(request.content)
            model_names.append(model_request["model"])
            messages = model_request["messages"]
            if messages[-1]["role"] == "tool":
                message = {"role": "assistant", "content": "Revenue is 50.00."}
            else:
                message = {
                    "role": "assistant",
                    "tool_calls": [
                        {
                            "id": "call-1",
                            "type": "function",
                            "function": {
                                "name": "preview_table",
                                "arguments": '{"table":"main.ai_agent.sales_gold","limit":1}',
                            },
                        }
                    ],
                }
            return httpx.Response(200, json={"choices": [{"message": message}]})
        return httpx.Response(
            200,
            json={
                "statement_id": "s1",
                "status": {"state": "SUCCEEDED"},
                "manifest": {"schema": {"columns": [{"name": "revenue"}]}},
                "result": {"data_array": [["50.00"]]},
            },
        )

    workspace = DatabricksClient(settings, httpx.MockTransport(workspace_response))
    server = uvicorn.Server(
        uvicorn.Config(create_app(settings, workspace), log_level="error", lifespan="on")
    )
    thread = threading.Thread(target=server.run, kwargs={"sockets": [listener]}, daemon=True)
    thread.start()
    try:
        deadline = time.monotonic() + 10
        while not server.started and thread.is_alive() and time.monotonic() < deadline:
            time.sleep(0.01)
        assert server.started, "API did not start"
        yield base_url, requests, model_names
    finally:
        server.should_exit = True
        thread.join(timeout=10)
        listener.close()
        assert not thread.is_alive(), "API did not stop"


async def test_real_http_mcp_and_agent(live_server, settings):
    url, requests, model_names = live_server
    headers = {"Authorization": f"Bearer {settings.api_key.get_secret_value()}"}
    async with httpx.AsyncClient(base_url=url, headers=headers, timeout=20) as client:
        assert (await client.get("/health")).status_code == 200
        response = await client.post("/chat", json={"message": "Show a revenue preview"})
        assert response.status_code == 200, response.text
        assert response.json() == {
            "answer": "Revenue is 50.00.",
            "tool_calls": [{"name": "preview_table", "succeeded": True}],
        }
    assert requests.count("/ai-gateway/mlflow/v1/chat/completions") == 2
    assert model_names == [settings.model_endpoint, settings.model_endpoint]
    assert "/api/2.0/sql/statements" in requests
    async with streamablehttp_client(f"{url}/mcp/", headers=headers) as (read, write, _):
        async with ClientSession(read, write) as session:
            await session.initialize()
            listed = await session.list_tools()
            assert len(listed.tools) == 5
            denied = await session.call_tool("preview_table", {"table": "private.finance.payroll"})
            assert denied.isError
            invalid_limit = await session.call_tool(
                "preview_table", {"table": "main.ai_agent.sales_gold", "limit": 101}
            )
            assert invalid_limit.isError
