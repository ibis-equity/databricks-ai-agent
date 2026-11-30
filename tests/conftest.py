from types import SimpleNamespace

import pytest

from databricks_agent.config import Settings


@pytest.fixture(autouse=True)
def isolated_sdk_auth(monkeypatch):
    monkeypatch.setattr(
        "databricks_agent.databricks.Config",
        lambda **_: SimpleNamespace(authenticate=lambda: {"Authorization": "Bearer test-token"}),
    )


@pytest.fixture
def settings():
    return Settings(
        _env_file=None,
        databricks_host="https://workspace.example.com",
        databricks_token="test-token",
        sql_warehouse_id="warehouse-1",
        model_endpoint="test-model",
        allowed_tables=["main.ai_agent.sales_gold", "main.ai_agent.sales_silver"],
        api_key="test-key-" + "x" * 32,
        allowed_pipeline_ids=["pipeline-1"],
    )
