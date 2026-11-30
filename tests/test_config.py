import pytest
from pydantic import ValidationError

from databricks_agent.config import Settings, qualified_table


@pytest.mark.parametrize(
    "table",
    ["main.sales", "main.schema.table; DROP TABLE x", "main.schema.`table`", "a.b.c.d"],
)
def test_reject_sql_identifiers(table):
    with pytest.raises(ValueError):
        qualified_table(table)


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("databricks_host", "http://workspace.example.com"),
        ("databricks_host", "https://user:password@workspace.example.com"),
        ("mcp_server_url", "http://remote.example.com/mcp"),
        ("api_key", "short"),
        ("allowed_tables", ["main.schema.table;drop"]),
        ("allowed_pipeline_ids", ["../other"]),
        ("mcp_databricks_auth", True),
    ],
)
def test_reject_invalid_settings(settings, field, value):
    data = settings.model_dump()
    data[field] = value
    with pytest.raises(ValidationError):
        Settings(_env_file=None, **data)


def test_pipeline_opt_in_requires_allowlist(settings):
    data = settings.model_dump()
    data.update(enable_pipeline_runs=True, allowed_pipeline_ids=[])
    with pytest.raises(ValidationError):
        Settings(_env_file=None, **data)


def test_apps_runtime_port_is_used(settings, monkeypatch):
    monkeypatch.setenv("DATABRICKS_APP_PORT", "9090")
    data = settings.model_dump(exclude={"mcp_server_url"})
    assert Settings(_env_file=None, **data).mcp_server_url == "http://127.0.0.1:9090/mcp/"
