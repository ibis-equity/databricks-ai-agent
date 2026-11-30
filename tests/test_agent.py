import json
from unittest.mock import AsyncMock

import pytest
from mcp.types import CallToolResult, ListToolsResult, TextContent, Tool

from databricks_agent.agent import Agent, AgentError, ChatRequest


def tool_call(name="list_tables", arguments="{}", call_id="call-1"):
    return {
        "role": "assistant",
        "tool_calls": [
            {
                "id": call_id,
                "type": "function",
                "function": {"name": name, "arguments": arguments},
            }
        ],
    }


def session_mock():
    session = AsyncMock()
    session.list_tools.return_value = ListToolsResult(
        tools=[Tool(name="list_tables", inputSchema={"type": "object", "properties": {}})]
    )
    session.call_tool.return_value = CallToolResult(
        content=[TextContent(type="text", text='{"tables":["main.ai_agent.sales_gold"]}')],
    )
    return session


async def test_agent_calls_tool_and_returns_answer(settings):
    workspace = AsyncMock()
    workspace.chat.side_effect = [
        tool_call(),
        {"role": "assistant", "content": "Available table: main.ai_agent.sales_gold"},
    ]
    session = session_mock()
    result = await Agent(settings, workspace).run_session(
        ChatRequest(message="List tables"), session
    )
    assert result.tool_calls[0].succeeded
    session.call_tool.assert_awaited_once_with("list_tables", {})
    assert workspace.chat.call_args.args[0][-1]["role"] == "tool"


@pytest.mark.parametrize(
    ("name", "arguments"), [("delete_table", "{}"), ("list_tables", "{"), ("list_tables", "[]")]
)
async def test_invalid_tool_call_is_reported(settings, name, arguments):
    workspace = AsyncMock()
    workspace.chat.side_effect = [
        tool_call(name, arguments),
        {"role": "assistant", "content": "The tool failed."},
    ]
    session = session_mock()
    result = await Agent(settings, workspace).run_session(ChatRequest(message="Test"), session)
    assert not result.tool_calls[0].succeeded
    assert "error" in json.loads(workspace.chat.call_args.args[0][-1]["content"])
    session.call_tool.assert_not_awaited()


async def test_step_budget_is_error_not_fake_success(settings):
    settings.max_agent_steps = 1
    workspace = AsyncMock()
    workspace.chat.return_value = tool_call()
    with pytest.raises(AgentError, match="step limit"):
        await Agent(settings, workspace).run_session(ChatRequest(message="Test"), session_mock())


async def test_duplicate_call_ids_rejected(settings):
    workspace = AsyncMock()
    workspace.chat.side_effect = [tool_call(), tool_call()]
    with pytest.raises(AgentError, match="duplicate"):
        await Agent(settings, workspace).run_session(ChatRequest(message="Test"), session_mock())


async def test_tool_call_budget(settings):
    settings.max_tool_calls = 1
    workspace = AsyncMock()
    workspace.chat.side_effect = [tool_call(), tool_call(call_id="call-2")]
    with pytest.raises(AgentError, match="tool-call limit"):
        await Agent(settings, workspace).run_session(ChatRequest(message="Test"), session_mock())


async def test_oversized_tool_result_is_explicit(settings):
    settings.max_tool_result_chars = 1000
    session = session_mock()
    session.call_tool.return_value = CallToolResult(
        content=[TextContent(type="text", text="x" * 2000)]
    )
    workspace = AsyncMock()
    workspace.chat.side_effect = [
        tool_call(),
        {"role": "assistant", "content": "Narrow the query."},
    ]
    result = await Agent(settings, workspace).run_session(ChatRequest(message="Test"), session)
    assert not result.tool_calls[0].succeeded
    assert json.loads(workspace.chat.call_args.args[0][-1]["content"])["truncated"]
