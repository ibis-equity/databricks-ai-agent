from datetime import date
from unittest.mock import AsyncMock

import pytest

from databricks_agent.tools import DataTools, create_mcp


async def test_table_allowlist_prevents_query(settings):
    client = AsyncMock()
    tools = DataTools(settings, client)
    with pytest.raises(ValueError):
        await tools.preview_table("private.finance.payroll")
    client.sql.assert_not_called()


async def test_preview_uses_parameter(settings):
    client = AsyncMock()
    await DataTools(settings, client).preview_table("main.ai_agent.sales_gold", 5)
    client.sql.assert_awaited_once_with(
        "SELECT * FROM `main`.`ai_agent`.`sales_gold` LIMIT :limit",
        [{"name": "limit", "value": "5", "type": "INT"}],
    )


async def test_sales_dates_are_parameters(settings):
    client = AsyncMock()
    tools = DataTools(settings, client)
    await tools.sales_summary(date(2026, 11, 1), date(2026, 11, 2))
    parameters = client.sql.call_args.args[1]
    assert parameters[0] == {"name": "start_date", "value": "2026-11-01", "type": "DATE"}
    with pytest.raises(ValueError):
        await tools.sales_summary(date(2026, 11, 2), date(2026, 11, 1))


async def test_show_permissions_is_limited_to_configured_catalog_and_schema(settings):
    settings.catalog = "configured_catalog"
    settings.schema_name = "configured_schema"
    client = AsyncMock()
    client.sql.side_effect = [{"rows": [["catalog grant"]]}, {"rows": [["schema grant"]]}]

    result = await DataTools(settings, client).show_permissions()

    assert result == {
        "catalog": "configured_catalog",
        "catalog_grants": {"rows": [["catalog grant"]]},
        "schema": "configured_catalog.configured_schema",
        "schema_grants": {"rows": [["schema grant"]]},
    }
    assert [call.args[0] for call in client.sql.await_args_list] == [
        "SHOW GRANTS ON CATALOG `configured_catalog`",
        "SHOW GRANTS ON SCHEMA `configured_catalog`.`configured_schema`",
    ]


async def test_mutations_disabled_and_not_mcp_tools(settings):
    client = AsyncMock()
    tools = DataTools(settings, client)
    with pytest.raises(PermissionError):
        await tools.start_pipeline("pipeline-1")
    client.request.assert_not_called()
    mcp = create_mcp(tools)
    names = {tool.name for tool in await mcp.list_tools()}
    assert names == {
        "list_tables",
        "describe_table",
        "preview_table",
        "sales_summary",
        "show_permissions",
        "pipeline_status",
    }


async def test_pipeline_opt_in_and_allowlist(settings):
    settings.enable_pipeline_runs = True
    client = AsyncMock()
    tools = DataTools(settings, client)
    with pytest.raises(ValueError):
        await tools.start_pipeline("unapproved")
    await tools.start_pipeline("pipeline-1")
    client.request.assert_awaited_once_with(
        "POST", "/api/2.0/pipelines/pipeline-1/updates", body={"full_refresh": False}
    )
