import asyncio
import json

import httpx
import pytest

from databricks_agent.databricks import DatabricksClient, DatabricksError


def completed(*, truncated=False):
    return {
        "statement_id": "statement-1",
        "status": {"state": "SUCCEEDED"},
        "manifest": {
            "schema": {"columns": [{"name": "revenue"}]},
            "truncated": truncated,
        },
        "result": {"data_array": [["50.00"]]},
    }


async def test_sql_bounded_parameterized(settings):
    def handler(request):
        body = json.loads(request.content)
        assert body["disposition"] == "INLINE"
        assert body["row_limit"] == settings.max_result_rows
        assert body["parameters"][0]["name"] == "limit"
        assert request.headers["authorization"] == "Bearer test-token"
        return httpx.Response(200, json=completed(truncated=True))

    client = DatabricksClient(settings, httpx.MockTransport(handler))
    try:
        result = await client.sql(
            "SELECT * FROM x LIMIT :limit", [{"name": "limit", "value": "10", "type": "INT"}]
        )
        assert result["rows"] == [["50.00"]]
        assert result["truncated"] is True
    finally:
        await client.close()


async def test_sql_polls(settings):
    paths = []

    def handler(request):
        paths.append(request.url.path)
        if request.method == "POST":
            return httpx.Response(
                200, json={"statement_id": "statement-1", "status": {"state": "PENDING"}}
            )
        return httpx.Response(200, json=completed())

    client = DatabricksClient(settings, httpx.MockTransport(handler))
    try:
        assert (await client.sql("SELECT 1"))["columns"] == ["revenue"]
        assert len(paths) == 2
    finally:
        await client.close()


async def test_timeout_cancels_sql(settings):
    settings.sql_timeout_seconds = 0.01
    paths = []

    def handler(request):
        paths.append(request.url.path)
        if request.url.path.endswith("/cancel"):
            return httpx.Response(200, json={})
        return httpx.Response(
            200, json={"statement_id": "statement-1", "status": {"state": "RUNNING"}}
        )

    client = DatabricksClient(settings, httpx.MockTransport(handler))
    try:
        with pytest.raises(TimeoutError):
            await client.sql("SELECT 1")
        assert paths[-1].endswith("/cancel")
    finally:
        await client.close()


async def test_task_cancellation_cancels_sql(settings):
    started = asyncio.Event()
    cancelled = asyncio.Event()

    def handler(request):
        if request.url.path.endswith("/cancel"):
            cancelled.set()
            return httpx.Response(200, json={})
        started.set()
        return httpx.Response(
            200, json={"statement_id": "statement-1", "status": {"state": "PENDING"}}
        )

    client = DatabricksClient(settings, httpx.MockTransport(handler))
    try:
        task = asyncio.create_task(client.sql("SELECT 1"))
        await started.wait()
        await asyncio.sleep(0.01)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        assert cancelled.is_set()
    finally:
        await client.close()


@pytest.mark.parametrize(
    "response",
    [
        httpx.Response(403, json={"error": "private detail"}),
        httpx.Response(200, json={"choices": []}),
        httpx.Response(200, json={"choices": [{"message": {"role": "user"}}]}),
    ],
)
async def test_bad_model_response_is_explicit_error(settings, response):
    client = DatabricksClient(settings, httpx.MockTransport(lambda _: response))
    try:
        with pytest.raises(DatabricksError):
            await client.chat([], [])
    finally:
        await client.close()


async def test_failed_sql_is_error(settings):
    client = DatabricksClient(
        settings,
        httpx.MockTransport(
            lambda _: httpx.Response(
                200, json={"statement_id": "statement-1", "status": {"state": "FAILED"}}
            )
        ),
    )
    try:
        with pytest.raises(DatabricksError):
            await client.sql("SELECT 1")
    finally:
        await client.close()


async def test_missing_sql_rows_are_not_silent_success(settings):
    response = completed()
    response["result"] = {}
    client = DatabricksClient(
        settings, httpx.MockTransport(lambda _: httpx.Response(200, json=response))
    )
    try:
        with pytest.raises(DatabricksError, match="invalid result"):
            await client.sql("SELECT 1")
    finally:
        await client.close()
