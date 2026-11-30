import os
import sys
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

pytest.importorskip("mlflow")

from databricks_agent.config import Settings  # noqa: E402
from scripts import deploy_agent  # noqa: E402


@pytest.mark.parametrize("existing", [False, True])
def test_deployment_config_and_secret_references(settings, monkeypatch, existing):
    endpoints = MagicMock()
    endpoints.list.return_value = [SimpleNamespace(name="agent")] if existing else []
    workspace = SimpleNamespace(
        config=SimpleNamespace(host=settings.databricks_host), serving_endpoints=endpoints
    )
    monkeypatch.setattr(deploy_agent, "WorkspaceClient", lambda: workspace)
    monkeypatch.setattr(
        deploy_agent,
        "Settings",
        lambda **values: Settings(_env_file=None, **values) if values else settings,
    )
    monkeypatch.setattr(deploy_agent.mlflow, "set_tracking_uri", lambda _: None)
    monkeypatch.setattr(deploy_agent.mlflow, "set_registry_uri", lambda _: None)
    monkeypatch.setattr(deploy_agent.mlflow, "start_run", MagicMock())
    monkeypatch.setenv("MODEL_ENDPOINT", "original-model")

    def log_model(**kwargs):
        assert os.environ["MODEL_ENDPOINT"] == "foundation-model"
        assert os.environ["MCP_SERVER_URL"] == "https://example.databricksapps.com/mcp/"
        assert kwargs["registered_model_name"] == "main.ai_agent.agent"
        return SimpleNamespace(registered_model_version=7)

    monkeypatch.setattr(deploy_agent.mlflow, "pyfunc", SimpleNamespace(log_model=log_model))
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "deploy_agent.py",
            "--registered-model",
            "main.ai_agent.agent",
            "--endpoint",
            "agent",
            "--mcp-url",
            "https://example.databricksapps.com/mcp/",
            "--mcp-databricks-auth",
            "--model-endpoint",
            "foundation-model",
            "--warehouse-id",
            "warehouse-1",
            "--secret-scope",
            "agent-secrets",
        ],
    )
    deploy_agent.main()
    assert os.environ["MODEL_ENDPOINT"] == "original-model"
    if existing:
        entity = endpoints.update_config_and_wait.call_args.kwargs["served_entities"][0]
        endpoints.create_and_wait.assert_not_called()
    else:
        entity = endpoints.create_and_wait.call_args.kwargs["config"].served_entities[0]
        endpoints.update_config_and_wait.assert_not_called()
    assert entity.entity_version == "7"
    assert entity.environment_vars["API_KEY"] == "{{secrets/agent-secrets/agent-api-key}}"
    assert entity.environment_vars["MCP_DATABRICKS_AUTH"] == "true"
