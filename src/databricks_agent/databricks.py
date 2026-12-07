import asyncio
import logging
import time
from typing import Any
from urllib.parse import quote

import httpx
from databricks.sdk.core import Config

from databricks_agent.config import Settings

logger = logging.getLogger(__name__)


class DatabricksError(RuntimeError):
    """A workspace request failed; details are kept out of public responses."""


class DatabricksClient:
    def __init__(self, settings: Settings, transport: httpx.AsyncBaseTransport | None = None):
        self.settings = settings
        self.auth = Config(
            host=settings.databricks_host,
            token=(
                settings.databricks_token.get_secret_value() if settings.databricks_token else None
            ),
        )
        self.http = httpx.AsyncClient(
            base_url=settings.databricks_host,
            timeout=settings.request_timeout_seconds,
            transport=transport,
            follow_redirects=False,
        )

    async def close(self) -> None:
        await self.http.aclose()

    async def request(
        self, method: str, path: str, *, body: dict[str, Any] | None = None
    ) -> dict[str, Any]:
        try:
            headers = await asyncio.to_thread(self.auth.authenticate)
            response = await self.http.request(method, path, headers=headers, json=body)
            response.raise_for_status()
            data = response.json()
        except (httpx.HTTPError, ValueError) as exc:
            raise DatabricksError(f"Databricks request failed: {method} {path}") from exc
        if not isinstance(data, dict):
            raise DatabricksError("Databricks returned a non-object response")
        return data

    async def chat(
        self, messages: list[dict[str, Any]], tools: list[dict[str, Any]]
    ) -> dict[str, Any]:
        response = await self.request(
            "POST",
            "/ai-gateway/mlflow/v1/chat/completions",
            body={
                "model": self.settings.model_endpoint,
                "messages": messages,
                "tools": tools,
                "tool_choice": "auto",
                "max_tokens": 2048,
                "temperature": 0.1,
            },
        )
        try:
            message = response["choices"][0]["message"]
        except (KeyError, IndexError, TypeError) as exc:
            raise DatabricksError("Model endpoint returned an invalid chat response") from exc
        if not isinstance(message, dict) or message.get("role") != "assistant":
            raise DatabricksError("Model endpoint returned an invalid assistant message")
        return message

    async def sql(
        self, statement: str, parameters: list[dict[str, str]] | None = None
    ) -> dict[str, Any]:
        result = await self.request(
            "POST",
            "/api/2.0/sql/statements",
            body={
                "warehouse_id": self.settings.sql_warehouse_id,
                "statement": statement,
                "parameters": parameters or [],
                "wait_timeout": "10s",
                "on_wait_timeout": "CONTINUE",
                "disposition": "INLINE",
                "format": "JSON_ARRAY",
                "row_limit": self.settings.max_result_rows,
                "byte_limit": 100000,
            },
        )
        statement_id = result.get("statement_id")
        if not isinstance(statement_id, str):
            raise DatabricksError("SQL response missing statement ID")
        path = f"/api/2.0/sql/statements/{quote(statement_id, safe='')}"
        deadline = time.monotonic() + self.settings.sql_timeout_seconds
        try:
            while result.get("status", {}).get("state") in {"PENDING", "RUNNING"}:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise TimeoutError("SQL statement timed out")
                await asyncio.sleep(min(0.5, remaining))
                async with asyncio.timeout(max(0.01, deadline - time.monotonic())):
                    result = await self.request("GET", path)
        except (TimeoutError, asyncio.CancelledError, DatabricksError):
            try:
                await asyncio.shield(self.request("POST", f"{path}/cancel", body={}))
            except DatabricksError:
                logger.exception("Could not cancel SQL statement %s", statement_id)
            raise
        if result.get("status", {}).get("state") != "SUCCEEDED":
            raise DatabricksError("SQL statement did not succeed")
        try:
            manifest = result["manifest"]
            columns = manifest["schema"]["columns"]
            chunk = result.get("result", {})
            rows = chunk.get("data_array")
            if rows is None and manifest.get("total_row_count") == 0:
                rows = []
            if (
                not isinstance(columns, list)
                or not all(isinstance(column.get("name"), str) for column in columns)
                or not isinstance(rows, list)
                or not all(isinstance(row, list) and len(row) == len(columns) for row in rows)
            ):
                raise ValueError("Invalid SQL result shape")
        except (KeyError, TypeError, AttributeError, ValueError) as exc:
            raise DatabricksError("SQL returned an invalid result") from exc
        return {
            "columns": [column["name"] for column in columns],
            "rows": rows,
            "truncated": bool(
                manifest.get("truncated") or chunk.get("next_chunk_index") is not None
            ),
            "statement_id": statement_id,
        }
