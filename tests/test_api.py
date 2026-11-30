from unittest.mock import AsyncMock

import pytest
from fastapi.testclient import TestClient

from databricks_agent.api import create_app
from databricks_agent.databricks import DatabricksError


def auth(settings):
    return {"Authorization": f"Bearer {settings.api_key.get_secret_value()}"}


def test_health_auth_and_validation(settings):
    workspace = AsyncMock()
    with TestClient(create_app(settings, workspace)) as client:
        assert client.get("/health").json() == {"status": "ok"}
        for path in ["/tables", "/mcp/", "/docs", "/ready"]:
            assert client.get(path).status_code == 401
        assert client.get("/tables", headers=auth(settings)).json()["tables"]
        assert (
            client.get(
                "/tables", headers={"X-API-Key": settings.api_key.get_secret_value()}
            ).status_code
            == 200
        )
        assert client.post("/chat", headers=auth(settings), json={"message": ""}).status_code == 422
        assert (
            client.get(
                "/tables/main.ai_agent.sales_gold/preview?limit=101", headers=auth(settings)
            ).status_code
            == 422
        )
        assert (
            client.get(
                "/tables/private.finance.payroll/preview", headers=auth(settings)
            ).status_code
            == 403
        )
    workspace.close.assert_awaited_once()


def test_pipeline_runs_require_confirmation_and_opt_in(settings):
    workspace = AsyncMock()
    with TestClient(create_app(settings, workspace)) as client:
        path = "/pipelines/pipeline-1/runs"
        assert client.post(path, headers=auth(settings), json={}).status_code == 400
        assert client.post(path, headers=auth(settings), json={"confirm": True}).status_code == 403
    workspace.request.assert_not_awaited()


def test_pipeline_runs_enabled(settings):
    settings.enable_pipeline_runs = True
    workspace = AsyncMock()
    workspace.request.return_value = {"update_id": "update-1"}
    with TestClient(create_app(settings, workspace)) as client:
        response = client.post(
            "/pipelines/pipeline-1/runs", headers=auth(settings), json={"confirm": True}
        )
        assert response.status_code == 202
        assert response.json()["update_id"] == "update-1"


@pytest.mark.parametrize(
    ("error", "status"),
    [(DatabricksError("private workspace details"), 502), (TimeoutError("private"), 504)],
)
def test_upstream_errors_do_not_leak_details(settings, error, status):
    workspace = AsyncMock()
    workspace.sql.side_effect = error
    with TestClient(create_app(settings, workspace)) as client:
        response = client.get("/tables/main.ai_agent.sales_gold/preview", headers=auth(settings))
        assert response.status_code == status
        assert "private" not in response.text
