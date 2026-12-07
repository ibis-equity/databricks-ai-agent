import argparse
import os
from pathlib import Path

import mlflow
from databricks.sdk import WorkspaceClient
from databricks.sdk.service.serving import (
    EndpointCoreConfigInput,
    ServedEntityInput,
    ServingEndpointDetailed,
)

from databricks_agent.config import Settings, qualified_table


def main() -> None:
    parser = argparse.ArgumentParser(description="Register and deploy the MLflow ResponsesAgent")
    parser.add_argument("--registered-model", required=True, help="catalog.schema.model")
    parser.add_argument("--endpoint", required=True)
    parser.add_argument("--mcp-url", required=True, help="Externally reachable HTTPS MCP URL")
    parser.add_argument("--mcp-databricks-auth", action="store_true", help="Databricks Apps MCP")
    parser.add_argument(
        "--model-endpoint",
        required=True,
        help="Unity Gateway model-service name, e.g. system.ai.gpt-oss-120b",
    )
    parser.add_argument("--warehouse-id", required=True)
    parser.add_argument("--catalog", default="main")
    parser.add_argument("--schema", default="ai_agent")
    parser.add_argument("--secret-scope", required=True)
    parser.add_argument("--api-key-secret", default="agent-api-key")
    parser.add_argument("--databricks-token-secret", default="databricks-token")
    args = parser.parse_args()
    qualified_table(args.registered_model)
    workspace = WorkspaceClient()
    configured = Settings()
    registration_config = Settings(
        **{
            **configured.model_dump(),
            "databricks_host": workspace.config.host,
            "mcp_server_url": args.mcp_url,
            "mcp_databricks_auth": args.mcp_databricks_auth,
            "model_endpoint": args.model_endpoint,
            "sql_warehouse_id": args.warehouse_id,
            "catalog": args.catalog,
            "schema_name": args.schema,
            "allowed_tables": [
                f"{args.catalog}.{args.schema}.sales_gold",
                f"{args.catalog}.{args.schema}.sales_silver",
            ],
        }
    )
    # MLflow executes predict during registration; use the same non-secret deployment config.
    logging_environment = {
        "DATABRICKS_HOST": registration_config.databricks_host,
        "MCP_SERVER_URL": registration_config.mcp_server_url,
        "MCP_DATABRICKS_AUTH": str(registration_config.mcp_databricks_auth).lower(),
        "MODEL_ENDPOINT": registration_config.model_endpoint,
        "SQL_WAREHOUSE_ID": registration_config.sql_warehouse_id,
        "CATALOG": registration_config.catalog,
        "SCHEMA_NAME": registration_config.schema_name,
        "ALLOWED_TABLES": (
            f'["{args.catalog}.{args.schema}.sales_gold",'
            f'"{args.catalog}.{args.schema}.sales_silver"]'
        ),
    }
    mlflow.set_tracking_uri("databricks")
    mlflow.set_registry_uri("databricks-uc")
    root = Path(__file__).resolve().parents[1]
    previous_environment = {key: os.environ.get(key) for key in logging_environment}
    try:
        os.environ.update(logging_environment)
        with mlflow.start_run():
            info = mlflow.pyfunc.log_model(
                name="agent",
                python_model=str(root / "src" / "databricks_agent" / "serving_model.py"),
                code_paths=[str(root / "src" / "databricks_agent")],
                pip_requirements=[
                    "mlflow>=3.1,<4",
                    "databricks-sdk>=0.60,<1",
                    "httpx>=0.28,<1",
                    "mcp>=1.20,<2",
                    "pydantic-settings>=2.7,<3",
                ],
                input_example={
                    "input": [{"role": "user", "content": "What tables are available?"}]
                },
                registered_model_name=args.registered_model,
            )
    finally:
        for key, value in previous_environment.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value
    version = info.registered_model_version
    if not version:
        raise RuntimeError("Model registration did not return a version")
    environment = {
        **logging_environment,
        "DATABRICKS_TOKEN": (f"{{{{secrets/{args.secret_scope}/{args.databricks_token_secret}}}}}"),
        "API_KEY": f"{{{{secrets/{args.secret_scope}/{args.api_key_secret}}}}}",
    }
    entities = [
        ServedEntityInput(
            entity_name=args.registered_model,
            entity_version=str(version),
            workload_size="Small",
            scale_to_zero_enabled=True,
            environment_vars=environment,
        )
    ]
    existing: ServingEndpointDetailed | None = next(
        (
            endpoint
            for endpoint in workspace.serving_endpoints.list()
            if endpoint.name == args.endpoint
        ),
        None,
    )
    if existing:
        workspace.serving_endpoints.update_config_and_wait(
            name=args.endpoint, served_entities=entities
        )
    else:
        workspace.serving_endpoints.create_and_wait(
            name=args.endpoint,
            config=EndpointCoreConfigInput(name=args.endpoint, served_entities=entities),
        )
    print(f"Deployed {args.registered_model} version {version} to {args.endpoint}")


if __name__ == "__main__":
    main()
