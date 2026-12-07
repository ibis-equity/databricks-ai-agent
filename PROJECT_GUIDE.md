# Databricks AI Agent: Complete Project and Operations Guide

This handbook explains the implemented project, its components, how they interact,
how to run it, and how to deploy and operate it. Examples use Windows PowerShell.
Run commands from the project directory unless a different directory is specified.
Replace angle-bracket placeholders with your own values; never commit credentials.

The authoritative implementation is the source code. This guide describes the
current functionality, not features that are merely possible in Databricks.

## Contents

1. [Purpose and scope](#1-purpose-and-scope)
2. [Architecture and execution flows](#2-architecture-and-execution-flows)
3. [Project structure and file responsibilities](#3-project-structure-and-file-responsibilities)
4. [Prerequisites and identities](#4-prerequisites-and-identities)
5. [Local installation and offline verification](#5-local-installation-and-offline-verification)
6. [Application configuration reference](#6-application-configuration-reference)
7. [Terraform infrastructure deployment](#7-terraform-infrastructure-deployment)
8. [Data ingestion and pipeline execution](#8-data-ingestion-and-pipeline-execution)
9. [Running and using FastAPI](#9-running-and-using-fastapi)
10. [MCP server, client, and tools](#10-mcp-server-client-and-tools)
11. [Agent reasoning and Databricks integration](#11-agent-reasoning-and-databricks-integration)
12. [Deploying FastAPI and MCP](#12-deploying-fastapi-and-mcp)
13. [MLflow and Model Serving deployment](#13-mlflow-and-model-serving-deployment)
14. [GitHub Actions and environment promotion](#14-github-actions-and-environment-promotion)
15. [Power BI reporting and DAX](#15-power-bi-reporting-and-dax)
16. [Testing and validation boundaries](#16-testing-and-validation-boundaries)
17. [Security, permissions, and data handling](#17-security-permissions-and-data-handling)
18. [Operations, cost, and maintenance](#18-operations-cost-and-maintenance)
19. [Troubleshooting](#19-troubleshooting)
20. [End-to-end acceptance checklist](#20-end-to-end-acceptance-checklist)
21. [Glossary](#21-glossary)

## 1. Purpose and scope

The project combines a Databricks lakehouse data pipeline, a tool-calling AI agent,
an authenticated API, standards-based MCP tools, Terraform provisioning, CI/CD,
and an Import-mode Power BI semantic model.

The sample domain is sales. An immutable sales order contains an order date,
customer, region, quantity, and unit price. The data pipeline validates orders
and generates daily regional revenue. The agent can inspect permitted tables
and answer questions using data retrieved through MCP. Power BI provides
deterministic business metrics and reporting independently of the AI agent.

### What is implemented

| Area | Implemented capability |
| --- | --- |
| FastAPI | Health/readiness, chat, table previews, pipeline status, explicitly gated pipeline runs |
| MCP | Streamable HTTP and stdio servers with five read-only tools |
| Agent | Databricks chat model invocation, MCP tool discovery/execution, bounded tool loop |
| Data | Auto Loader bronze streaming table, validated silver, quarantine, aggregated gold |
| Terraform | Schema, managed volume, workspace code, pipeline/job, grants, ACLs |
| CI/CD | Checks on relevant PRs/pushes; Terraform deployment for test/dev/production pushes |
| Model Serving | MLflow ResponsesAgent adapter, model registration, endpoint create/update script |
| Power BI | TMDL model, Power Query, 19 DAX measures, theme, validation queries, visual build instructions |
| Packaging | Installable Python package, Docker image definition, Databricks Apps startup configuration |

### What is not automatically created or provided

The project does not provision cloud networks or Databricks workspaces/catalogs,
create a Unity Gateway model service or SQL warehouse, issue credentials,
create Power BI workspaces, build a binary `.pbix`, publish a report, or refresh
Power BI automatically. Terraform does not deploy the FastAPI App or the
MLflow agent endpoint. Those are separate deployment steps.

There is no web chat frontend, vector search/RAG index, durable conversation
store, streaming chat response, CDC ingestion, per-user API authorization, or
Power BI row-level security in the current implementation.

**Important repository limitation:** `.github` is inside this project at your
requested location, while the current Git repository root is two levels above
the project. GitHub cannot discover workflows at this nested location.
Section 14 explains the required activation choices without moving anything.

## 2. Architecture and execution flows

### 2.1 Data and application architecture

```text
                              EXISTING DATABRICKS WORKSPACE
                        +-----------------------------------------+
Immutable JSON batches  | Unity Catalog managed landing volume    |
----------------------->|   /Volumes/<catalog>/<schema>/landing/   |
                        |                  |                      |
                        |          Auto Loader ingestion          |
                        |                  v                      |
                        |         sales_bronze (streaming)         |
                        |            |             |              |
                        |      clean/validate   invalid rows      |
                        |            v             v              |
                        |        sales_silver  sales_quarantine    |
                        |            |                            |
                        |            v                            |
                        |         sales_gold                      |
                        +-------------+---------------------------+
                                      |
                       SQL warehouse / Statement Execution API
                                      |
                   +------------------+--------------------+
                   |                                       |
              MCP tools                              Power BI Import
                   ^                                 Sales fact table
                   |                                  DAX measures
           MCP HTTP or stdio                              |
                   ^                                 Report visuals
                   |
          MCP client inside Agent
                   ^
                   | tool instructions/results
                   v
       Unity Gateway model service
                   ^
                   |
       FastAPI /chat OR MLflow ResponsesAgent
                   ^
                   |
          Authenticated application caller
```

The AI agent and Power BI share the same governed source data but do not call
each other. Power BI calculates metrics from imported silver rows. The agent's
sales-summary tool queries gold for daily regional aggregates.

### 2.2 A chat request, step by step

1. The caller sends `POST /chat` with an application API key.
2. Middleware checks the key before the endpoint executes.
3. Pydantic validates message length, history length, and supported roles.
4. The request enters a per-worker semaphore with eight available slots.
5. The agent connects to the configured MCP server and initializes a session.
6. MCP returns its tool definitions and JSON input schemas.
7. The agent sends the system prompt, caller-supplied history, user question,
   and available tools to the configured Unity Gateway model service.
8. The model either returns an answer or requests one or more tool calls.
9. The agent validates call IDs, names, JSON arguments, and call budget.
10. MCP executes the requested read-only handler.
11. The handler checks the allowlist, constructs controlled SQL or a pipeline
    status request, and uses Databricks authentication.
12. Tool results are returned to the model as tool messages.
13. Steps 7-12 repeat until the model produces text or a limit/error stops the request.
14. The API returns the answer and a compact list of tool names/success flags.

Tool calls are executed sequentially within this loop, even if the model returns
several in one response. The API does not persist the conversation.

### 2.3 A deployment, step by step

Terraform authenticates to an existing workspace, provisions the schema and
volume, applies grants, uploads pipeline code, and creates the pipeline and job.
An operator uploads input and explicitly runs the job. Only pipeline execution
creates the data tables/views. The application is configured with the resulting
schema/table names and uses an existing SQL warehouse and Unity Gateway model service.

Power BI and optional Model Serving deployment happen after these data and MCP
dependencies are ready.

## 3. Project structure and file responsibilities

```text
databrick_ai_agent\
  main.py
  pyproject.toml
  requirements.txt
  .env.example
  .gitignore
  Dockerfile
  .dockerignore
  app.yaml
  databricks.yml
  README.md
  PROJECT_GUIDE.md
  src\databricks_agent\
    __init__.py
    config.py
    databricks.py
    tools.py
    agent.py
    api.py
    mcp_server.py
    serving_model.py
  pipelines\sales.py
  data\sample_sales.json
  scripts\
    bootstrap.sql
    deploy_agent.py
    terraform_deploy.ps1
    build_powerbi_model.py
  terraform\
    versions.tf
    variables.tf
    main.tf
    outputs.tf
    .terraform.lock.hcl
    backend.hcl.example
    environments\test.tfvars
    environments\dev.tfvars
    environments\production.tfvars
    tests\deployment.tftest.hcl
  .github\workflows\databricks-deploy.yml
  powerbi\
    README.md
    sales-model.tmdl
    theme.json
    validation.dax
    model\
      model.tmdl
      expressions.tmdl
      relationships.tmdl
      tables\Sales.tmdl
      tables\Calendar.tmdl
      tables\Region.tmdl
  tests\
```

| File/component | Responsibility |
| --- | --- |
| `main.py` | Convenience launcher for Uvicorn on loopback port 8000 |
| `pyproject.toml` | Package metadata, dependencies/extras, pytest settings, Ruff rules |
| `requirements.txt` | Installs the local project for the Databricks Apps build |
| `.env.example` | Credential-free application configuration template |
| `config.py` | Typed settings, URL/identifier validation, allowlists, execution limits |
| `databricks.py` | SDK authentication plus async REST requests, SQL polling/cancellation, chat invocation |
| `tools.py` | Governed data operations and registration of the five MCP tools |
| `agent.py` | Request/response types, system prompt, MCP client, model/tool execution loop |
| `api.py` | App lifespan, HTTP authentication, REST routes, error responses, MCP mount |
| `mcp_server.py` | Standalone stdio MCP entry point |
| `serving_model.py` | MLflow ResponsesAgent adapter and models-from-code entry point |
| `pipelines\sales.py` | Spark declarative ingestion, quality rules, deduplication, aggregation |
| `terraform\main.tf` | Resource graph and permissions for one environment |
| `terraform\versions.tf` | Terraform/provider constraints and partial remote backend |
| `terraform\variables.tf` | Deployment inputs and identity/environment validation |
| `terraform\outputs.tf` | Names, IDs, input directory, and application table allowlist |
| `terraform\environments` | Environment and isolated schema defaults |
| `.terraform.lock.hcl` | Checked-in provider selection/checksums; not a state file |
| `terraform_deploy.ps1` | Backend selection, saved plan inspection, guarded apply, cleanup |
| `deploy_agent.py` | MLflow registration and Model Serving endpoint creation/update |
| `bootstrap.sql` / `databricks.yml` | Legacy/manual provisioning and bundle examples, not current CI ownership |
| `build_powerbi_model.py` | Generates a single Desktop TMDL script from canonical model files |
| `powerbi\model` | Canonical Power Query, DAX, columns, dimensions, relationships |
| `powerbi\sales-model.tmdl` | Generated `createOrReplace` script for Desktop TMDL view |
| `powerbi\validation.dax` | Queries and expected values for Desktop verification |
| `Dockerfile` | Python 3.12 image running the API as a non-root user |
| `app.yaml` | Databricks Apps command, environment resource bindings, process health check |
| Workflow | Checks, push-to-environment mapping, Terraform deployment gate |

The `.venv`, `.idea`, caches, Terraform working directory, state/plan files, and
local credential files are development artifacts, not deployable source.

## 4. Prerequisites and identities

### 4.1 Software

| Software | Required for |
| --- | --- |
| Python 3.11+ | API, MCP, tests, Python deployment scripts |
| Python 3.12 | Recommended to match CI and the Docker image |
| PowerShell | Commands and Terraform deployment/safeguard scripts |
| Databricks CLI | Workspace authentication checks, input uploads, explicit job runs |
| Terraform 1.9+ and below 2.0 | Infrastructure; CI currently selects 1.15.6 |
| Java 17+ | Optional local PySpark tests; CI includes Java 17 |
| Docker | Optional container build/run |
| Current Power BI Desktop on Windows | Model import, DAX execution, report construction |
| Git/GitHub access | Source control and CI/CD |

Terraform selects the Databricks provider through the lock file and the
`~> 1.145.0` constraint. Python dependencies have compatible version ranges;
there is not a full Python dependency lock file in this project.

### 4.2 Existing services

You need a Unity Catalog-enabled Databricks workspace with an existing catalog,
serverless Lakeflow pipeline support, a SQL warehouse, and a Unity Gateway
model service supporting function/tool calls. The model setting is the
fully qualified model-service name, such as `system.ai.gpt-oss-120b`.

Infrastructure deployment also needs an HCP Terraform organization and one
precreated workspace for each environment, configured for **Local execution**.
Optional Model Serving deployment needs a UC model registry destination and
secret scope. Power BI publication needs licensed Power BI workspaces/capacity.

### 4.3 Keep identities separate

| Identity | Purpose and key permissions |
| --- | --- |
| Provisioning principal | Create schemas/files/pipelines/jobs, manage configured grants/ACLs, assign run-as identity |
| Pipeline principal | Run pipeline/job, read input volume, create/update data tables |
| Agent/API principal | Query permitted data and model service, inspect allowed pipeline status |
| Upload principal | Write immutable JSON batches to the landing volume |
| Reporting refresh principal | Query silver through a SQL warehouse and refresh Power BI |
| Model Serving caller/runtime principal | Invoke served agent; runtime also calls foundation model and HTTPS MCP |

Terraform requires different pipeline and agent application IDs. These must be
service principal **application UUIDs**, not display names, client secrets, or
workspace numeric SCIM IDs.

The provisioning identity must be allowed to assign the pipeline identity as
`run_as`, including the applicable `servicePrincipal/user` role. Terraform does
not provision the identities or that delegation.

Do not use provisioning credentials in the API merely because they work.
Application allowlists cannot compensate for excessive underlying privileges.

## 5. Local installation and offline verification

### 5.1 Choose the project directory

```powershell
Set-Location C:\path\to\databrick_ai_agent
python --version
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"
```

`-e` installs the package in editable mode: source edits are used without
reinstalling after each change. Explicit virtual-environment executable paths
avoid relying on a persistent shell activation.

### 5.2 Optional dependency groups

```powershell
# Include MLflow packaging/serving tests.
.\.venv\Scripts\python.exe -m pip install -e ".[dev,serving]"

# Include local Spark transformations and all optional tests.
.\.venv\Scripts\python.exe -m pip install -e ".[dev,serving,pipeline-test]"
```

The `pipeline-test` extra is for local verification. The API does not run Spark
or need PySpark in its normal runtime. Managed pipelines execute on Databricks.

### 5.3 Verify without Databricks credentials

```powershell
.\.venv\Scripts\python.exe -m pip check
.\.venv\Scripts\ruff.exe check .
.\.venv\Scripts\ruff.exe format --check .
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe .\scripts\build_powerbi_model.py --check
```

Tests use isolated SDK authentication and mocked workspace/model responses.
Integration tests start a real local HTTP server and actual MCP sessions, but
Databricks HTTP traffic is mocked. Stdio is also tested through its real protocol.
MLflow and Spark tests are skipped if their optional dependencies are absent.

For infrastructure-only offline verification:

```powershell
terraform -chdir=terraform init -backend=false -input=false -lockfile=readonly
terraform -chdir=terraform fmt -check -recursive
terraform -chdir=terraform validate
terraform -chdir=terraform test
.\tests\test_terraform_deploy.ps1
```

Provider installation requires registry access on first initialization, but mocked
Terraform tests do not require workspace credentials or create live resources.
`init -backend=false` is not a deployment: it deliberately avoids HCP state.

## 6. Application configuration reference

### 6.1 Create `.env`

```powershell
# Do this only if .env does not already contain your configured values.
Copy-Item .env.example .env
.\.venv\Scripts\python.exe -c "import secrets; print(secrets.token_urlsafe(32))"
```

Put the generated secret in `API_KEY`, and edit the remaining values locally.
The `.env` template uses `ai_agent`, while Terraform defaults use environment
suffixes. For the test deployment change:

```dotenv
CATALOG=main
SCHEMA_NAME=ai_agent_test
ALLOWED_TABLES=["main.ai_agent_test.sales_gold","main.ai_agent_test.sales_silver"]
```

An environment-variable setting overrides its `.env` counterpart. This matters
after running Terraform with provisioning credentials in the same terminal.
Start the API in a clean terminal or explicitly switch to the agent identity.
The `.env` file is resolved from the process working directory.

### 6.2 Required and connection settings

| Variable | Required/default | Meaning |
| --- | --- | --- |
| `DATABRICKS_HOST` | Required | HTTPS workspace origin; no API path, embedded credentials, query, or fragment |
| `DATABRICKS_TOKEN` | Optional | Local PAT; omit/leave empty for SDK-supported OAuth/profile authentication |
| `SQL_WAREHOUSE_ID` | Required, nonempty | Existing SQL warehouse ID |
| `MODEL_ENDPOINT` | Required, nonempty | Fully qualified tool-calling Unity Gateway model-service name |
| `CATALOG` | `main` | Catalog for the sales-summary gold table |
| `SCHEMA_NAME` | `ai_agent` | Schema for the sales-summary gold table |
| `ALLOWED_TABLES` | Required, nonempty JSON array | Fully qualified catalog.schema.table names |
| `API_KEY` | Required, at least 32 characters | Application/MCP shared secret; distinct from Databricks credentials |
| `MCP_SERVER_URL` | Loopback URL | Default uses `DATABRICKS_APP_PORT`, otherwise 8000, ending `/mcp/` |
| `MCP_DATABRICKS_AUTH` | `false` | Forward SDK authentication to an explicitly configured Databricks Apps MCP URL |
| `ENABLE_PIPELINE_RUNS` | `false` | Enable only the explicit HTTP mutation endpoint |
| `ALLOWED_PIPELINE_IDS` | `[]` | IDs permitted for status inspection and optional HTTP runs |

URLs outside loopback require HTTPS for MCP. With `MCP_DATABRICKS_AUTH=true`,
the configured host must end in `.databricksapps.com`. The agent always sends
`X-API-Key`; the optional SDK bearer authentication is an additional Apps gate.

Catalog/schema/table names are restricted to simple SQL identifiers beginning
with a letter or underscore. Unsupported quoted/hyphenated names require a
deliberate code change rather than inserting raw SQL text into configuration.

Array settings must be valid JSON, for example:

```dotenv
ALLOWED_PIPELINE_IDS=["<pipeline-id>"]
```

### 6.3 Execution limits

| Variable | Default | Allowed range / meaning |
| --- | --- | --- |
| `REQUEST_TIMEOUT_SECONDS` | 60 | Greater than 0, up to 300; workspace HTTP client timeout |
| `SQL_TIMEOUT_SECONDS` | 120 | Greater than 0, up to 600; SQL polling window after statement submission |
| `MAX_AGENT_STEPS` | 8 | 1-20 model iterations |
| `MAX_TOOL_CALLS` | 16 | 1-40 total requested tool calls per chat |
| `MAX_RESULT_ROWS` | 100 | 1-1000 SQL response row limit |
| `MAX_TOOL_RESULT_CHARS` | 20000 | 1000-100000 serialized characters per tool result in model context |

Other limits are currently fixed in code:

| Limit | Value |
| --- | --- |
| Incoming message/history item text | 1-16000 characters each |
| History entries | At most 20 |
| API chat wall-clock timeout | 300 seconds including waiting for a concurrency slot |
| Model Serving adapter timeout | 300 seconds |
| Concurrent API chats | Eight per worker |
| Model output request | `max_tokens=2048`, `temperature=0.1` |
| SQL initial server wait | 10 seconds, then continue/poll |
| SQL inline byte limit | 100000 bytes |
| Preview requested row count | 1-100 |

The model's context limit may be lower than the combined permitted text/history
size. These guards are not a tokenizer-based total context accounting system.
They also do not provide distributed rate limiting.

### 6.4 Databricks authentication

For local development, a PAT can be supplied through `.env`. For OAuth M2M,
configure SDK/CLI-compatible environment variables:

```powershell
$env:DATABRICKS_AUTH_TYPE = "oauth-m2m"
$env:DATABRICKS_HOST = "https://<workspace-host>"
$env:DATABRICKS_CLIENT_ID = "<agent-application-id>"
$env:DATABRICKS_CLIENT_SECRET = "<agent-oauth-secret>"
```

Do not also set a PAT unintentionally. Verify your intended profile/identity
through Databricks CLI or workspace tooling before making data requests.
SDK, CLI, Terraform, Apps, and Power BI each have their own authentication
integration; the application `API_KEY` is not accepted as a Databricks token.

## 7. Terraform infrastructure deployment

### 7.1 Environment isolation

| Git branch | Environment | Default schema | HCP workspace when prefix is `databricks-ai-agent` |
| --- | --- | --- | --- |
| `test` | test | `ai_agent_test` | `databricks-ai-agent-test` |
| `dev` | dev | `ai_agent_dev` | `databricks-ai-agent-dev` |
| `main` | production | `ai_agent_production` | `databricks-ai-agent-production` |

Create all three HCP workspaces before deploying. Set execution mode to **Local**.
Terraform runs locally/on a GitHub runner; HCP supplies remote state and locking,
not remote execution. Do not configure independent VCS-driven HCP applies.

Use separate identities/workspaces where possible. If environments share a
catalog, do not manage the same principal's catalog grants from different states.
The granular grant resource is authoritative for one principal/securable pair.

### 7.2 Resources and dependency graph

| Terraform resource | What it creates/manages |
| --- | --- |
| `databricks_schema.agent` | Dedicated environment schema |
| `databricks_volume.landing` | Managed `landing` volume in that schema |
| `databricks_grant.catalog_use` | USE_CATALOG for pipeline and agent |
| `databricks_grant.pipeline_schema` | USE_SCHEMA, CREATE_TABLE, SELECT, MODIFY, REFRESH |
| `databricks_grant.pipeline_source` | Pipeline READ_VOLUME |
| `databricks_grant.agent_schema` | Agent USE_SCHEMA and inherited SELECT |
| `databricks_directory.code` | `/Shared/terraform/databricks-ai-agent/<environment>` |
| `databricks_workspace_file.sales` | Uploaded `sales.py`; pipeline uses its Workspace filesystem path |
| `databricks_permissions.code` | Pipeline identity CAN_READ on its code directory |
| `databricks_pipeline.sales` | Serverless, triggered, current-channel Lakeflow pipeline |
| `databricks_permissions.pipeline` | Pipeline identity CAN_RUN; agent CAN_VIEW |
| `databricks_job.refresh_sales` | One-task job triggering the pipeline; max concurrency one |
| `databricks_permissions.job` | Pipeline identity CAN_MANAGE_RUN on the job |

The pipeline depends on grants and code access. The job depends on pipeline
permissions. The source path is derived from the managed volume; it is not an
arbitrary source override in the current Terraform configuration.

Development mode is true for test/dev and false for production. Continuous mode
is false for all environments. There is no automatic job schedule.

### 7.3 Configure and preview infrastructure

```powershell
terraform login
$env:DATABRICKS_HOST = "https://<workspace-host>"
$env:DATABRICKS_AUTH_TYPE = "oauth-m2m"
$env:DATABRICKS_CLIENT_ID = "<provisioning-application-id>"
$env:DATABRICKS_CLIENT_SECRET = "<provisioning-oauth-secret>"
$env:TF_VAR_catalog = "main"
$env:TF_VAR_pipeline_principal_id = "<pipeline-application-uuid>"
$env:TF_VAR_agent_principal_id = "<agent-application-uuid>"

.\scripts\terraform_deploy.ps1 `
  -Environment test `
  -Organization <hcp-organization> `
  -WorkspacePrefix databricks-ai-agent `
  -PlanOnly
```

The environment tfvars supply `environment` and `schema_name`; the environment
variables supply catalog and principal IDs. Change the environment tfvars before
first deployment if you need different schema defaults.

The script generates a temporary JSON backend configuration selecting the exact
HCP workspace, initializes with the checked-in lock file, validates, creates a
saved plan, inspects its JSON, and rejects any delete action. Replacements contain
a delete action and are therefore rejected too.

### 7.4 Apply after review

```powershell
.\scripts\terraform_deploy.ps1 `
  -Environment test `
  -Organization <hcp-organization> `
  -WorkspacePrefix databricks-ai-agent

terraform -chdir=terraform output
terraform -chdir=terraform output -json allowed_tables
```

The second invocation replans against current state; it does not reuse the
previous `-PlanOnly` file, which was deleted. Within that invocation, the apply
uses exactly its saved and inspected plan. Locks wait up to five minutes.

Temporary backend and plan files are removed in `finally`, including on failure.
The initialized `.terraform` directory remains and identifies the last backend.
Do not run concurrent deployment scripts from one local checkout: temporary file
names and local backend metadata are shared. Remote locking is not a local file lock.

### 7.5 Outputs

| Output | How to use it |
| --- | --- |
| `schema` | Verify the selected data environment |
| `source_path` | Upload immutable input under this directory |
| `pipeline_id` | Configure API status allowlist and locate the pipeline |
| `refresh_job_id` | Explicitly trigger data updates |
| `allowed_tables` | Populate application `ALLOWED_TABLES` |

`terraform output` reads the last initialized backend; it does not select an
environment from a tfvars file. Reinitialize through the appropriate deployment
script before switching environments. Terraform credentials are not read from
the application's `.env` automatically.

### 7.6 Destruction and existing resources

Schema, volume, and pipeline have `prevent_destroy`; schema also has
`force_destroy=false`. The deployment script additionally rejects deletions for
every resource. These guards do not block non-destructive privilege changes or
every potentially disruptive update; review all plans.

If schemas/volumes already exist, do not simply apply and expect adoption.
Import them into the correct initialized state with matching variables:

```powershell
terraform -chdir=terraform import `
  -var-file=environments\test.tfvars `
  databricks_schema.agent main.ai_agent_test

terraform -chdir=terraform import `
  -var-file=environments\test.tfvars `
  databricks_volume.landing main.ai_agent_test.landing
```

Other resources need their own matching imports, including pipelines/jobs by ID.
The old bundle configuration is a legacy alternative, not another owner of the
same objects. A pipeline cannot safely compete with another pipeline for existing
pipeline-owned tables. Migrate ownership deliberately or use new isolated schemas.
Never run bundle deploy and Terraform against the same resources.

## 8. Data ingestion and pipeline execution

### 8.1 Input contract

The sample file is newline-delimited JSON: one object per line, not one JSON array.

```json
{"order_id":"o-1001","order_date":"2026-11-01","customer_id":"c-1","region":"east","quantity":2,"unit_price":25.00}
```

| Field | Source type | Contract |
| --- | --- | --- |
| `order_id` | STRING | Nonempty immutable identifier |
| `order_date` | STRING | Convertible to a date |
| `customer_id` | STRING | Nonempty customer identifier |
| `region` | STRING | Nonempty; normalized uppercase |
| `quantity` | INT | Greater than zero |
| `unit_price` | DECIMAL(18,2) | Zero or positive |

One row represents a whole order, not one order line. If the real system contains
multiple lines per order, the uniqueness rule and reporting order count need redesign.

### 8.2 Bronze: incremental raw ingestion

`sales_bronze` uses `spark.readStream` with `cloudFiles` Auto Loader for JSON.
An explicit source schema is supplied, and schema evolution uses rescue mode.
Databricks manages pipeline execution/checkpointing. The code does not configure
a separate application-side checkpoint or run a streaming query in FastAPI.

Each row retains `_source_file` from file metadata and `_ingested_at` from
ingestion time. Input paths are configured with `sales.source_path`.

Do not overwrite an old filename to represent a changed order. Use immutable
new filenames and an append-only contract. This is not a CDC/upsert pipeline.
Rescued/source-schema problems still need source-quality investigation; the
current silver validity expression does not explicitly inspect rescued columns.

### 8.3 Cleaning and quality rules

`clean_sales` trims order/customer/region text, converts dates with `try_cast`,
uppercases the region, and calculates:

```text
revenue = quantity * unit_price, cast to DECIMAL(28,2)
```

Invalid date casts produce null rather than a fabricated date. `VALID_SALE`
requires nonempty IDs/region, a real date, positive quantity, nonnegative price,
and nonnull revenue.

### 8.4 Silver and duplicates

Silver batch-reads bronze into a materialized view, drops exact duplicates across
the cleaned output columns, and counts remaining versions per `order_id`.
Ingestion metadata is not part of this duplicate key.

`expect_or_drop("valid_sale", ...)` enforces row validity; the
`expect_or_fail("unique_order", "_order_versions = 1")` rule enforces immutable
order uniqueness. Conflicting versions cause an update failure rather than
arbitrary last-write-wins selection.

Validation and uniqueness are separate expectations; do not assume that adding
an invalid conflicting version can never trigger a uniqueness failure. Correct
upstream immutable-order violations instead of relying on expectation ordering.

### 8.5 Quarantine

`sales_quarantine` is a materialized view of cleaned rows failing the validity
expression, with null predicate results treated as invalid.
It is not a full incident/audit store: it does not attach a detailed reason code,
retain provenance after cleaning, or automatically isolate uniqueness conflicts.
Conflicting valid versions are primarily surfaced by the failing silver expectation.

### 8.6 Gold

`sales_gold` groups valid silver rows by date and region:

```text
order_count = number of silver rows in the group
revenue = sum of silver revenue
```

Gold does not contain units/customer counts or individual orders. That is why
Power BI imports silver rather than gold for its complete KPI set.

### 8.7 Upload and run

After applying the test environment, authenticate the CLI as an identity permitted
to upload and run the job. Use paths from Terraform outputs:

```powershell
$sourcePath = terraform -chdir=terraform output -raw source_path
$jobId = terraform -chdir=terraform output -raw refresh_job_id

databricks fs mkdir "dbfs:$sourcePath"
databricks fs cp .\data\sample_sales.json "dbfs:$sourcePath/batch-001.json"
databricks jobs run-now $jobId
```

CLI commands are separate processes; inspect their exit codes/output before
continuing. `run-now` acceptance does not prove the pipeline succeeded. Monitor
the Jobs/Pipelines UI and expectation results through completion.

Volume locations shown here are Databricks paths, not Windows filesystem paths.

### 8.8 Verify the sample

Run SQL in the selected workspace/warehouse:

```sql
SELECT * FROM main.ai_agent_test.sales_gold ORDER BY order_date, region;
SELECT COUNT(*) AS valid_orders FROM main.ai_agent_test.sales_silver;
SELECT COUNT(*) AS invalid_rows FROM main.ai_agent_test.sales_quarantine;
```

| Date | Region | Orders | Revenue |
| --- | --- | --- | --- |
| 2026-11-01 | EAST | 125 | 11200.00 |
| 2026-11-01 | WEST | 125 | 13360.00 |
| 2026-11-02 | EAST | 125 | 14185.00 |
| 2026-11-02 | WEST | 124 | 13775.00 |

The synthetic file has exactly 500 entries, including the original four examples.
Expected totals: 499 silver orders, one quarantine row, revenue 52520.00,
1492 units, 50 distinct customers. Expectations assume only the provided sample
has been loaded. Additional batches legitimately change totals.

## 9. Running and using FastAPI

### 9.1 Start the service

Use a clean terminal configured as the agent identity, with the correct `.env`:

```powershell
.\.venv\Scripts\python.exe -m uvicorn databricks_agent.api:app `
  --host 127.0.0.1 --port 8000
```

Alternatively:

```powershell
.\.venv\Scripts\python.exe main.py
```

The app lifespan creates settings, workspace client, tools, agent, semaphore,
and the mounted MCP server session manager. Shutdown closes workspace HTTP
connections. Startup configuration/authentication failures must be fixed before
the service is considered ready.

If changing the local port, update `MCP_SERVER_URL` to that same port. The
standalone loopback HTTP service is not a public production deployment.

### 9.2 Endpoint reference

| Method/path | Input | Result |
| --- | --- | --- |
| `GET /health` | None, no key | Process/lifespan status |
| `GET /ready` | API key | Warehouse metadata access check |
| `POST /chat` | Message/history JSON | Answer and tool trace |
| `GET /tables` | API key | Configured table names |
| `GET /tables/{table}/preview` | Qualified table; `limit=1..100` | Columns, rows, truncation flag, statement ID |
| `GET /pipelines/{pipeline_id}` | Allowlisted ID | Pipeline state/latest updates |
| `POST /pipelines/{pipeline_id}/runs` | `{"confirm":true}` plus opt-in config | Accepted update response |
| `/mcp/` | MCP protocol and API key | Streamable HTTP tool protocol |
| `GET /openapi.json` | API key | REST API schema |
| `/docs` | API key | Swagger UI |

`/health` is not a Databricks connectivity test. `/ready` does not check model
compatibility, table existence, MCP connectivity, or a successful warehouse query.
`/tables` also does not verify existence: it returns the allowlist configuration.

### 9.3 Call health, readiness, and previews

```powershell
$base = "http://127.0.0.1:8000"
$headers = @{ "X-API-Key" = "<your-application-api-key>" }

Invoke-RestMethod "$base/health"
Invoke-RestMethod "$base/ready" -Headers $headers
Invoke-RestMethod "$base/tables" -Headers $headers
Invoke-RestMethod "$base/tables/main.ai_agent_test.sales_gold/preview?limit=10" `
  -Headers $headers
```

Preview output uses arrays aligned with the `columns` list rather than a list
of row objects. SQL result values may be represented as strings depending on
the workspace API's JSON format. Consumers should use column/schema knowledge.
Preview has no ordering clause and is not a deterministic sorted report.

### 9.4 Send a chat question

```powershell
$body = @{
    message = "Show daily revenue by region from 2026-11-01 through 2026-11-02."
} | ConvertTo-Json

$answer = Invoke-RestMethod "$base/chat" -Method Post -Headers $headers `
  -ContentType "application/json" -Body $body
$answer | ConvertTo-Json -Depth 10
```

Example response shape, not a promise of exact model wording/tool sequence:

```json
{
  "answer": "Revenue for the requested dates is ...",
  "tool_calls": [
    {"name": "sales_summary", "succeeded": true}
  ]
}
```

LLM output is nondeterministic. The agent may first inspect tables/schema. A
success flag means protocol/tool execution succeeded, not that every natural-
language conclusion has been independently verified.

### 9.5 Multi-turn chat

```powershell
$body = @{
    message = "How does EAST compare with WEST?"
    history = @(
        @{ role = "user"; content = "Show revenue for November 1 and 2, 2026." }
        @{ role = "assistant"; content = "<previous answer text>" }
    )
} | ConvertTo-Json -Depth 10

Invoke-RestMethod "$base/chat" -Method Post -Headers $headers `
  -ContentType "application/json" -Body $body
```

Only text `user` and `assistant` roles are accepted in history. Caller-supplied
history is not an authenticated transcript and should not be treated as evidence
of a prior authorized mutation. The agent cannot mutate pipelines regardless.

### 9.6 Explicit pipeline runs

To use the HTTP mutation endpoint, configure:

```dotenv
ENABLE_PIPELINE_RUNS=true
ALLOWED_PIPELINE_IDS=["<approved-pipeline-id>"]
```

The API's Databricks identity also needs CAN_RUN on that pipeline. Terraform's
default **agent** identity receives CAN_VIEW, not CAN_RUN, so the switch alone
does not grant execution rights.

```powershell
Invoke-RestMethod "$base/pipelines/<pipeline-id>/runs" -Method Post `
  -Headers $headers -ContentType "application/json" `
  -Body '{"confirm":true}'
```

A 202 response indicates the update was accepted, not completed. The call always
uses `full_refresh=false`. It is deliberately absent from MCP/model tools.
Avoid exposing privileged mutation credentials through the general read-only API
without a reviewed operational design.

### 9.7 Error behavior

| HTTP status | Typical meaning |
| --- | --- |
| 401 | Missing/invalid application key |
| 403 | Table/pipeline not allowlisted, runs disabled, or denied local tool policy |
| 400 | Explicit run confirmation missing |
| 422 | Request validation failure, such as invalid limit or empty message |
| 502 | Handled Databricks/agent upstream failure |
| 504 | Handled timeout |
| 500 | An unhandled failure; inspect server logs |

Not every transport/SDK exception is normalized to 502. MCP transport failures,
unexpected authentication errors, or unsupported upstream shapes may surface
differently. Investigate logs rather than assuming all failures have one status.

Authenticated OpenAPI UI requires a header-capable browser/proxy setup. Opening
`/docs` directly without a key is expected to fail; fetch `/openapi.json` with
an authenticated client when needed.

## 10. MCP server, client, and tools

MCP is the Model Context Protocol. The server publishes tool metadata and
validates arguments, while a client discovers and invokes tools through a
standard protocol. It is not another LLM and does not reason about a question.

### 10.1 Tool inventory

| Tool | Arguments | Operation |
| --- | --- | --- |
| `list_tables` | None | Return configured allowed tables |
| `describe_table` | `table` | `DESCRIBE TABLE` on an allowlisted identifier |
| `preview_table` | `table`, optional `limit=10` | Bounded `SELECT *` preview with parameterized limit |
| `sales_summary` | `start_date`, `end_date` | Gold rows for inclusive ISO date range, ordered date/region |
| `pipeline_status` | `pipeline_id` | Workspace pipeline metadata read for an approved ID |

The `sales_summary` tool resolves gold from `CATALOG` and `SCHEMA_NAME`; that
fully qualified name must also be present in `ALLOWED_TABLES`.

Tool annotations declare read-only/non-destructive behavior. The hard boundary
is the handler implementation and underlying Databricks permissions, not the hint.
There is no arbitrary `execute_sql`, file-write, shell, or pipeline-start MCP tool.

### 10.2 HTTP transport

FastAPI mounts a stateless, JSON-response MCP app at `/mcp/`. Use the trailing
slash consistently. It supports MCP initialization/discovery/calls, not ordinary
REST `GET` calls to tool-name paths.

A minimal client using the project's pinned MCP 1.x API:

```python
import asyncio

from mcp import ClientSession
from mcp.client.streamable_http import streamablehttp_client


async def inspect_tools():
    async with streamablehttp_client(
        "http://127.0.0.1:8000/mcp/",
        headers={"X-API-Key": "<application-api-key>"},
    ) as (read, write, _):
        async with ClientSession(read, write) as session:
            await session.initialize()
            tools = await session.list_tools()
            print([tool.name for tool in tools.tools])
            result = await session.call_tool(
                "sales_summary",
                {"start_date": "2026-11-01", "end_date": "2026-11-02"},
            )
            print(result.model_dump(mode="json"))


asyncio.run(inspect_tools())
```

Never embed real secrets in saved examples. Supply the header from protected
runtime configuration in an actual client.

### 10.3 Stdio transport

```powershell
.\.venv\Scripts\python.exe -m databricks_agent.mcp_server
```

Normally an MCP host launches this process and owns stdin/stdout. A terminal
appearing to wait is not necessarily a failure; it may be waiting for protocol
messages. Do not add ordinary stdout logging to a stdio protocol server.

The process loads the same settings/tools and closes its Databricks client on
exit. There is no HTTP middleware in stdio; trust depends on the local MCP host
and process/environment boundary.

### 10.4 Remote Apps authentication

For MCP behind Databricks Apps, the caller needs two separate credentials:
an OAuth bearer token accepted by the Apps gateway and `X-API-Key` accepted by
the application. `MCP_DATABRICKS_AUTH=true` instructs the built-in agent client
to add SDK authentication for this scenario.

## 11. Agent reasoning and Databricks integration

### 11.1 System prompt and guardrails

The system prompt asks the model to ground data claims in tools, inspect schema,
treat tool content as untrusted data, disclose truncation/failures, and avoid
inventing successful actions. This reduces obvious errors but does not prove
the answer's factual correctness or eliminate prompt injection.

Hard limits include table/pipeline allowlists, controlled SQL, read-only tool
inventory, model-step/tool-call budgets, and UC grants.

### 11.2 Model/tool loop

MCP schemas are translated to the model's OpenAI-compatible function tool format.
The endpoint receives messages plus `tools`, `tool_choice="auto"`, temperature,
and max output tokens. The returned object must include an assistant message.

Unknown tools/invalid JSON arguments become explicit error messages back to the
model. Malformed/duplicate call IDs or exceeded budgets stop the agent.
Oversized tool results are replaced with an explicit context-budget error asking
for a narrower query; the trace marks that tool result unsuccessful.

The agent rejects a paginated tool catalog beyond the first page. That is
adequate for the five built-in tools, not a general-purpose paginated MCP registry.

There is no direct general SQL-generation path: the model chooses among fixed
business tools. Consequently it cannot answer every possible arbitrary analytics
question from this tool inventory.

### 11.3 REST client

`DatabricksClient` uses the Databricks SDK `Config` for authentication and `httpx`
for async HTTP. SDK authentication is obtained in a thread so it does not perform
blocking work directly in the event loop. Redirect following is disabled.

The Unity Gateway chat-completions endpoint is:

```text
POST /ai-gateway/mlflow/v1/chat/completions
```

The request body includes `MODEL_ENDPOINT` as the `model` value.

The SQL endpoint is:

```text
POST /api/2.0/sql/statements
```

SQL submits inline JSON-array output, bound parameters, and row/byte limits.
Pending/running statements are polled approximately every half-second. On a
polling timeout, cancellation, or handled polling failure, cancellation is
attempted and cancellation failures are logged.

The SQL polling budget starts after initial submission. If cancellation/network
failure occurs before a statement ID is known, the client cannot reliably cancel
that server-side statement; monitor warehouse/query history.

Only the returned inline chunk is exposed. Additional chunk indicators mark
`truncated=true`; the implementation does not fetch all pages. Never treat a
truncated summary as a guaranteed complete total.

## 12. Deploying FastAPI and MCP

### 12.1 Databricks Apps

Create an App in the intended workspace and attach resources:

| Resource binding name | Required access |
| --- | --- |
| `sql-warehouse` | CAN_USE on the chosen warehouse |
| `agent-api-key` | READ on the secret holding the application key |

Update `app.yaml` catalog, schema, and allowed tables to match the environment.
The supplied file still contains `main.ai_agent` defaults.

The App runtime principal needs `EXECUTE` on the configured model service,
`USE CATALOG` on `system`, and `USE SCHEMA` on `system.ai`.
The Apps build installs `requirements.txt`, which installs this project.
The command starts Uvicorn on `DATABRICKS_APP_PORT`. Apps supplies its workspace
host and OAuth identity environment. The default MCP loopback URL follows the
Apps port unless explicitly overridden.

Deploy project source through your organization's supported Apps deployment
workflow/UI. Terraform in this repository does not create or deploy the App.
Grant its runtime principal UC read access; it may differ from the principal
configured in Terraform, so do not assume grants are inherited automatically.

The configured `/health` startup probe confirms the process is healthy, not
end-to-end data/model access. Check `/ready`, a preview, and `/chat` separately.

### 12.2 Container

```powershell
docker build -t databricks-ai-agent .
docker run --rm -p 127.0.0.1:8000:8000 --env-file .env databricks-ai-agent
```

The Dockerfile installs only core dependencies, creates a non-root user, and
runs Uvicorn. It does not contain Terraform, Power BI, or Spark runtime code.
`.dockerignore` excludes local secrets/development artifacts from build context.

Docker `--env-file` requires actual environment values. It does not execute
PowerShell expressions or retrieve profiles from your host automatically.
If using OAuth, provide the needed client authentication values through the
container platform's secret management; a host CLI profile is not copied in.

Use HTTPS and an authenticated gateway for externally reachable deployments.
Run one Uvicorn worker per container and scale replicas deliberately. The built-in
semaphore is per worker/replica, and there is no cross-replica rate limiter.

## 13. MLflow and Model Serving deployment

### 13.1 The model service and agent endpoint are different

Do not confuse:

| Service | Role |
| --- | --- |
| Unity Gateway model service | Existing chat model called by `DatabricksClient.chat` |
| Lakehouse agent endpoint | Optional MLflow-wrapped orchestration deployed by `deploy_agent.py` |

The deployed lakehouse agent still needs the Unity Gateway model service and
HTTPS MCP. Do not configure it to call itself as its model service.

### 13.2 Adapter behavior

`LakehouseResponsesAgent` implements MLflow's ResponsesAgent interface.
It accepts user/assistant text messages, including supported text content blocks,
requires the final message to be a user message, builds `ChatRequest`, and calls
the same `Agent`. The output is a ResponsesAgent text item plus tool trace metadata.

Each prediction creates its own settings/client and closes the client afterward.
There is no streaming implementation, image support, arbitrary external tool
output replay, or durable memory.

### 13.3 Preparation

Deploy reachable HTTPS MCP first. Create a secret scope containing:

| Default secret key | Contents |
| --- | --- |
| `agent-api-key` | Same application key accepted by the target MCP server |
| `databricks-token` | Token for the serving runtime principal to invoke the foundation model and, if needed, Apps |

Secrets are referenced in endpoint environment configuration, not hardcoded into
the model source. Scope/key names can be changed with deployment flags.
The runtime token is still a credential requiring rotation and appropriate grants.

For registration, configure a working local `.env`/SDK identity and the correct
MCP application key. MLflow executes the example prediction during model logging.
Registration is therefore not entirely offline.

`WorkspaceClient()` in the deployment script uses standard SDK authentication;
it does not automatically load the application's `.env` into its environment.
Configure SDK/CLI environment/profile authentication for registration explicitly.
Choose the intended MLflow experiment in your workspace as required by its policies.

### 13.4 Deploy

```powershell
.\.venv\Scripts\python.exe -m pip install -e ".[serving]"

.\.venv\Scripts\python.exe .\scripts\deploy_agent.py `
  --registered-model main.ai_agent_test.lakehouse_agent `
  --endpoint test-lakehouse-agent `
  --mcp-url https://<app-host>.databricksapps.com/mcp/ `
  --mcp-databricks-auth `
  --model-endpoint <foundation-model-endpoint> `
  --warehouse-id <warehouse-id> `
  --catalog main `
  --schema ai_agent_test `
  --secret-scope <secret-scope>
```

Omit `--mcp-databricks-auth` when using a non-Apps HTTPS MCP gateway.
Other flags are `--api-key-secret` and `--databricks-token-secret`.

The script registers a UC model with code paths/dependencies, obtains its version,
and creates or updates the requested serving endpoint with a Small workload and
scale-to-zero enabled. It waits for endpoint configuration readiness.
An update replaces the served entity configuration; do not point it at an
unrelated multi-model endpoint expecting its configuration to be preserved.

Allow runtime network egress to the workspace and MCP host. Check target serving
runtime Python compatibility with the project's Python 3.11+ dependencies.

### 13.5 Invoke

Send a Databricks-authenticated request to the deployed agent endpoint:

```json
{
  "input": [
    {"role": "user", "content": "Which tables can you access?"}
  ]
}
```

The endpoint request format is different from FastAPI's `{"message": ...}`.
Inspect serving logs and make a successful live invocation after endpoint
configuration completes; readiness alone is not an agent correctness check.

## 14. GitHub Actions and environment promotion

### 14.1 Workflow location must be resolved

The file exists at project-local `.github\workflows\databricks-deploy.yml`.
GitHub only loads workflows from `.github\workflows` at the repository root.

To activate in the current enclosing repository, place the workflow at that
root while retaining the existing project-relative working/cache/artifact paths.
Alternatively, make the project a standalone repository and update workflow
configuration for that layout:

| Setting | Current enclosing-repository assumption | Standalone-project assumption |
| --- | --- | --- |
| Default working directory | `PythonProject\databrick_ai_agent` | `.` |
| Path filters | Project prefix plus workflow path | Relevant project files and `.github/workflows/...` |
| Python cache dependency path | Prefixed `pyproject.toml` | `pyproject.toml` |
| Test artifact path | Prefixed `test-results.xml` | `test-results.xml` |

This guide does not perform either repository restructuring operation.
The current workflow is a stored definition, not an active hosted deployment.

### 14.2 Checks job

Relevant pushes/PRs targeting test/dev/main select a Windows runner, Python 3.12,
Java 17, and Terraform. Checks include:

1. Terraform formatting, backend-free init, validation, mocked infrastructure tests.
2. PowerShell deployment guard scenarios.
3. Python installation with dev/serving/pipeline-test extras.
4. Dependency consistency, Ruff lint and formatting.
5. Generated Power BI script consistency.
6. Python unit/integration/Spark/MLflow/reporting tests.
7. Upload of JUnit test results when available.

These are local/mock checks, not live Terraform plans on pull requests.
The workflow does not invoke a DAX engine or publish Power BI.

### 14.3 Deployment job

Only pushes can select/deploy an environment. The job requires checks and branch
mapping to succeed, references its GitHub environment, and serializes deployments
per environment with `cancel-in-progress=false`.

The deployment supplies OAuth M2M and HCP credentials, requires settings to be
nonempty, and runs `terraform_deploy.ps1`. It does not deploy Apps, Model Serving,
upload sample data, start pipelines, or refresh Power BI.

GitHub concurrency may replace an older pending deployment with a newer one;
it is not a guarantee every commit is deployed. HCP state locks also coordinate
other Terraform operations but do not prevent live Databricks runs.

### 14.4 GitHub environment settings

Create environments named `test`, `dev`, and `production`:

| Type | Name |
| --- | --- |
| Variable | `DATABRICKS_HOST` |
| Variable | `DATABRICKS_CATALOG` |
| Variable | `DATABRICKS_PIPELINE_PRINCIPAL_ID` |
| Variable | `DATABRICKS_AGENT_PRINCIPAL_ID` |
| Variable | `HCP_TERRAFORM_ORGANIZATION` |
| Variable | `HCP_TERRAFORM_WORKSPACE_PREFIX` |
| Secret | `DATABRICKS_CLIENT_ID` |
| Secret | `DATABRICKS_CLIENT_SECRET` |
| Secret | `HCP_TERRAFORM_TOKEN` |

Use branch restrictions per environment. Configure production required reviewers,
prevent self-approval where supported, and protect `main` with reviewed PRs/checks.
The YAML references an environment but cannot itself configure its reviewer policy.
Production approval gates the whole deploy job; this implementation does not
provide a separate human approval specifically between Terraform plan and apply.

Promote reviewed changes through test, then dev, then main. Live acceptance
checks must be performed in each environment, not inferred from a lower environment.

## 15. Power BI reporting and DAX

Detailed visual mappings are also in [powerbi/README.md](powerbi/README.md).

### 15.1 Why the reporting model imports silver

Silver retains one row per order, its quantity, customer, region, date, and
revenue. Gold is already aggregated and cannot provide all the same metrics.
Import mode loads a snapshot into Power BI; report interactions then evaluate
DAX against the imported model rather than requesting every visual from FastAPI.

### 15.2 Model components

| Component | Purpose |
| --- | --- |
| Sales fact | Seven explicitly selected silver columns, typed in Power Query |
| Calendar dimension | Continuous full-year date table with month/year sorting |
| Region dimension | Distinct region values |
| Relationships | Calendar/Region one-to-many, single direction to Sales |
| DAX measures | Explicit KPIs, comparisons, region share/rank, coverage |

The Calendar includes the year before the first order for comparison coverage.
For nonempty old data it does not automatically extend through the current year.
It is Gregorian, not a fiscal/business-day calendar.

### 15.3 Load into Desktop

1. Create a blank report in current Power BI Desktop.
2. Disable automatic date/time for the current file.
3. Open TMDL view and paste `powerbi\sales-model.tmdl`.
4. Edit parameter defaults: hostname without HTTPS, warehouse HTTP path, catalog,
   and the correct environment schema.
5. Apply, then refresh and authenticate through Data source settings/connector UI.
6. Mark Calendar as the date table using Calendar[Date].
7. Verify active, single-direction dimension relationships and sort columns.
8. Load `powerbi\theme.json` and construct report pages.

The Sales partition uses `Databricks.Catalogs` navigation and explicitly locates
exactly one `sales_silver` Table/View. Connector/runtime differences may require
using Desktop-generated navigation for your installed cloud-specific connector.
Do not work around missing table/permission errors by loading an unrelated table.

Credentials belong in Power BI's protected connection settings, not M/TMDL.
Applying `createOrReplace` replaces the named tables and their child metadata;
use a blank model initially and preserve custom changes in canonical source.

### 15.4 All 19 measures

| Measure | Calculation / behavior |
| --- | --- |
| Revenue | Sum of imported revenue |
| Orders | Count of order-grain rows |
| Units | Sum quantity |
| Customers | Distinct customer IDs |
| Average Order Value | Revenue divided by Orders |
| Units per Order | Units divided by Orders |
| Revenue per Unit | Revenue divided by Units |
| Revenue MTD | Calendar month-to-date revenue |
| Revenue YTD | Calendar year-to-date revenue |
| Revenue Previous Month | Shift current calendar selection back one month |
| Revenue Previous Year | Same selected period in prior year |
| Revenue MoM % | Current-minus-prior-month divided by prior-month |
| Revenue YoY % | Current-minus-prior-year divided by prior-year |
| Orders Previous Year | Prior-year order count |
| Orders YoY % | Order count growth versus prior year |
| Revenue Share of Selected Regions | Share preserving date and slicer-selected regional context |
| Region Revenue Rank | Dense descending rank among selected nonblank regions |
| Last Order Date | Maximum order date in current filter context |
| First Order Date | Minimum order date in current filter context |

Representative DAX:

```dax
Revenue = SUM(Sales[Revenue Amount])
Orders = COUNTROWS(Sales)
Units = SUM(Sales[Quantity])
Average Order Value = DIVIDE([Revenue], [Orders])

Revenue Previous Month =
    CALCULATE([Revenue], DATEADD('Calendar'[Date], -1, MONTH))

Revenue Share of Selected Regions =
    DIVIDE(
        [Revenue],
        CALCULATE([Revenue], ALLSELECTED('Region'[Region]))
    )
```

Growth measures explicitly keep missing baselines/current values blank, and
`DIVIDE` returns blank for a zero denominator. No baseline is not zero growth.
Dense tied regions share a rank; total rows do not show a fabricated region rank.

### 15.5 Metric interpretation

Revenue is quantity times unit price in one business currency. There is no
discount/refund/tax/margin/currency conversion logic. Decimal formatting omits a
currency symbol intentionally. Power Query fixed decimal has a smaller numeric
range than the lakehouse decimal; extreme values can fail refresh.

Average Order Value is a ratio of totals, not the average of regional AOVs.
Distinct customers are non-additive across periods/regions. An order-line input
would make the current `COUNTROWS` Orders measure incorrect.

Use a single selected month for MoM cards and contiguous date contexts for
date-shift comparisons. Prior-month/year measures shift the chosen dates using
standard DAX semantics; they are not automatic matched elapsed-day comparisons.
Do not silently compare a partial current month with a full prior month.

### 15.6 Report pages

| Page | Main visuals |
| --- | --- |
| Executive overview | Revenue/orders/units/AOV cards, MoM/YoY cards, daily trend, regional revenue, coverage |
| Regional performance | Regional KPI matrix, share/rank, monthly regional columns, regional AOV |
| Monthly/yearly trends | Monthly current/prior revenue, growth matrix, YTD curve |

Use Calendar and Region dimensions for slicers/axes, not hidden fact fields.
Sort Year Month numerically, label periods/currency, and distinguish last order
date from actual semantic-model refresh time.

### 15.7 Verify and publish

Execute `powerbi\validation.dax` in Desktop's DAX query view.
Sample all-data results are Revenue 52520, Orders 499, Units 1492, Customers 50,
AOV approximately 105.25. EAST revenue is 25385 (48.33% share);
WEST revenue is 27135 (51.67% share).

DAX queries do not automatically inherit report-page slicers. Add explicit DAX
filters when verifying filtered contexts.

Publish separately to environment-specific Power BI workspaces, configure the
matching source parameters/credentials, and schedule refresh after successful
data pipeline updates. No automated Power BI refresh task is implemented.

Import data is available under Power BI sharing/security rules. UC policies apply
as the refresh identity, not each report viewer. No RLS exists in this kit; add
and test it before sharing region-restricted data.

### 15.8 Maintain the model

Edit canonical files under `powerbi\model`, then regenerate:

```powershell
.\.venv\Scripts\python.exe .\scripts\build_powerbi_model.py
.\.venv\Scripts\python.exe .\scripts\build_powerbi_model.py --check
```

The generator combines parameters, tables, and relationships into a Desktop
script. It does not replace the entire Model object or generate report visuals.
The canonical `model.tmdl` supports folder serialization but is not copied as
a whole-model replacement in the generated script.

## 16. Testing and validation boundaries

| Test file | Coverage |
| --- | --- |
| `test_config.py` | Settings validation, identifiers, URL/key/allowlist policy, Apps port |
| `test_databricks.py` | Bound SQL requests, polling, cancellation, invalid upstream responses |
| `test_tools.py` | Table/pipeline allowlists, parameters, read-only MCP inventory, mutation opt-in |
| `test_agent.py` | Tool loop, bad calls, duplicate IDs, budgets, oversized results |
| `test_api.py` | Middleware, request validation, mutation gates, safe handled-error responses |
| `test_integration.py` | Real HTTP FastAPI -> MCP -> tool execution with mocked Databricks/model |
| `test_stdio.py` | Real stdio initialization/discovery/read tool call |
| `test_serving.py` | MLflow text contract, model save/load with isolated responses |
| `test_deploy.py` | Endpoint create/update configuration and secret references |
| `test_pipeline.py` | Local Spark transformations, sample gold/quarantine, duplicate detection, KPI baselines |
| `test_powerbi.py` | Generated script consistency, model contracts, theme |
| `test_terraform_deploy.ps1` | Apply/plan-only, delete/replacement rejection, init failure/cleanup |
| `terraform\tests\deployment.tftest.hcl` | Mock environment settings, source/run-as wiring, separate identities |

Local Spark tests replace declarative decorators to test DataFrame logic. They
do not execute the managed Lakeflow expectation engine or Auto Loader service.
Power BI tests check files/contracts, not live DAX evaluation or connector refresh.

The model folder has been parsed with Microsoft's TMDL serializer during
development; that is metadata validation, not query correctness certification.
CI currently does not repeat that external .NET serializer check.

Do not treat a passing suite as proof of live permissions, warehouse/model
compatibility, network egress, Apps deployment, or Power BI refresh. Those require
target-environment checks from section 20.

## 17. Security, permissions, and data handling

### 17.1 Hard boundaries

The API authenticates a shared service key using constant-time comparison.
It does not map users to separate UC identities. All workspace data requests
execute as the configured service/runtime principal.

The model cannot select raw SQL or invoke a mutation tool. Identifier allowlists
and bound parameters constrain the implemented queries. UC grants are the
underlying authorization boundary.

Terraform's agent grant is schema-wide inherited SELECT, including future tables,
bronze, and quarantine. The API exposes only its configured allowlist, but the
principal may query more directly. Use a dedicated schema and a reviewed
table-level policy if that broader read scope is unacceptable.

### 17.2 Sensitive data and model context

Preview returns actual columns/rows and can expose customer IDs. Tool results are
sent to the configured model service. Apply appropriate UC masking/row filtering
and model data-governance policies before allowing sensitive datasets.

The application does not implement a durable prompt/answer store. However,
Databricks inference/query history, Apps logs, MLflow tracing, Power BI caches,
gateway logs, and CI artifacts may record metadata or content according to their
configuration. "No application database" does not mean no platform retention.

Keep credentials out of code, plans/artifacts/logs, sample files, and model source.
Terraform state/plan content can be sensitive even if credentials are supplied by
environment. Protect HCP tokens/state and never publish saved plans casually.

### 17.3 Production controls still needed

Use HTTPS, restricted egress, identity-aware ingress, least-privilege principals,
rate limiting, key rotation, monitoring, audit retention policies, and explicit
Power BI audience security. Configure production review rules in GitHub.
Do not expose a provisioning principal, writable MCP tools, or direct Uvicorn
service as a shortcut to operational convenience.

## 18. Operations, cost, and maintenance

### 18.1 Recommended operating sequence

1. Apply reviewed infrastructure updates during a safe execution window.
2. Upload immutable source batches as the upload identity.
3. Trigger the refresh job and wait for pipeline/expectation success.
4. Verify schema/sample or business reconciliation queries.
5. Confirm application previews/chat against the updated data.
6. Refresh Power BI and verify report totals/refresh history.

Pipeline and Power BI refresh are separate: one succeeding does not automatically
trigger or prove the other.

### 18.2 Monitoring

Monitor API process health, authenticated readiness, upstream latency/errors,
SQL statement history, pipeline expectations/update history, job outcomes, serving
endpoint logs, Power BI refresh failures, CI results, and Terraform state locks.

Logs currently use standard Python logging and Uvicorn facilities. There is no
custom metrics endpoint, alert routing system, distributed tracing configuration,
or centralized dashboard provisioned by this code.

### 18.3 Cost

Costs can come from the SQL warehouse, model inference, serverless pipeline
execution, serving endpoint workload, App hosting/container runtime, Power BI
capacity/licenses, and HCP/GitHub usage. Triggered pipelines are not free simply
because continuous mode is disabled.

Each agent iteration may call the model again. Large previews/context increase
token usage. SQL previews can still scan data; row limits bound returned data,
not necessarily the cost of every query. Small workloads/scale-to-zero can add
latency after inactivity.

### 18.4 Updates and rollback

Change source through reviewed commits; validate locally and in CI. Update Python
dependency manifests deliberately, and review Terraform lock changes with
`terraform init -upgrade` only as an intentional provider upgrade.

Rollback is a reviewed source/configuration redeployment, not deletion of state
or resources. Pipeline data semantics and existing checkpoints may require
additional planning. Never overwrite historical source to "undo" an order.
Existing models/Apps need their own version/redeployment procedure.

Do not remove `prevent_destroy`, force unlock state, or delete `.terraform`/state
to bypass an unexplained plan. Investigate ownership/backend mismatch first.

## 19. Troubleshooting

| Symptom | Likely cause / next diagnostic |
| --- | --- |
| `ModuleNotFoundError: databricks_agent` | Install package with the intended virtual-environment Python |
| Startup missing settings | Correct `.env` working directory and required values |
| Invalid JSON setting | Use JSON arrays with double-quoted elements |
| Unexpected provisioning identity in API | Environment overrides `.env`; use a clean terminal/agent credentials |
| 401 on `/docs` or `/tables` | Supply X-API-Key; browser address navigation sends no custom key |
| `/health` passes but queries fail | Health is process-only; inspect warehouse access, grants, table existence |
| `/ready` passes but chat fails | Readiness does not validate model tool support or MCP connectivity |
| MCP connection refused | Wrong loopback port/URL, API not running, or port change without configuration |
| MCP Apps 401 | Gateway OAuth/CAN_USE or application key missing; two authentication layers |
| Table not allowlisted | Align ALLOWED_TABLES with catalog/schema; no automatic discovery permission |
| Table/view not found | Terraform does not create data tables until the pipeline runs successfully |
| Model response lacks tool calls/text | Wrong/incompatible endpoint or unsupported response format |
| Step/call budget exceeded | Narrow the task; inspect repeated failures before increasing limits |
| Query/tool marked truncated | Narrow dates/preview; returned chunk is not a complete dataset |
| SQL cancellation logged as failed | Check query history and network/authentication; cancellation is best effort |
| Pipeline unique_order failure | Conflicting immutable order versions; inspect source and silver expectations |
| Quarantine unexpectedly empty | It tracks validity failures, not every uniqueness/schema incident |
| Terraform backend initialization needed | Run deployment script for the intended HCP workspace |
| HCP token/workspace error | Verify organization, exact prefix/environment name, permissions, Local execution |
| Terraform apply says object already exists | Import/migrate matching resources or choose isolated new names |
| Terraform deletion/replacement blocked | Investigate why replacement is proposed; do not blindly disable guards |
| Wrong Terraform output environment | Last initialized backend differs; reinitialize intentionally |
| CI never appears | Workflow is nested below repository root; resolve section 14 layout |
| CI missing environment setting | Configure mapped GitHub environment variables/secrets |
| Production applies without human review | Required reviewers are not configured in GitHub environment settings |
| Spark tests skipped | Install pipeline-test extra; verify Java availability |
| Serving registration fails during logging | MLflow executes example against actual model/MCP; verify local config/auth |
| Serving endpoint ready but requests fail | Inspect runtime token, egress, dependency compatibility, MCP key |
| Power BI connector/navigation failure | Verify warehouse HTTP path, credentials, schema and Desktop connector generation |
| Power BI MoM/YoY blank | Baseline/current data missing or zero denominator; sample has no history |
| Power BI AOV total differs from row average | Correct ratio-of-totals behavior |
| Power BI dates sort alphabetically | Restore numeric month/year-month sort-by columns |
| Power BI data stale | Import snapshot needs a successful refresh after pipeline update |
| Power BI viewers see all regions | No RLS is implemented; slicers do not enforce authorization |

For live failures, capture the relevant environment, resource IDs, timestamps,
status, and sanitized error logs. Do not send secrets or unrestricted row payloads
to unrelated logging/support destinations.

## 20. End-to-end acceptance checklist

Use this as a release checklist, not as a claim that live deployment has already
been completed.

### Infrastructure

- Correct workspace/catalog and separate environment identities selected.
- Correct HCP workspace initialized with Local execution and restricted access.
- Terraform plan reviewed; no unintended privilege changes or replacements.
- Schema, landing volume, code, pipeline, job, grants, and ACLs present.
- Output IDs/names match the selected environment.

### Data

- Immutable input uploaded through an authorized identity.
- Job and pipeline update complete successfully, not merely accepted.
- Validity/uniqueness expectations checked in Databricks.
- Gold/business reconciliation SQL returns expected values.
- Quarantine reviewed and source-quality ownership assigned.

### API and MCP

- API uses agent credentials, not provisioning credentials.
- `/health`, `/ready`, allowed preview, and a live chat succeed.
- Wrong key and unauthorized table/pipeline requests fail.
- HTTP/stdio MCP clients discover the intended five read-only tools.
- Truncation and failure cases are handled by callers.
- Pipeline run endpoint remains disabled unless explicitly authorized.

### Optional Model Serving

- HTTPS MCP reachable with correct gateway/application authentication.
- Secret references and runtime principal verified.
- Model version registered in the intended UC location.
- Agent endpoint live invocation succeeds and does not recursively call itself.

### Power BI

- Environment-specific parameters and protected credentials configured.
- Calendar marked as date table; relationships and sorts correct.
- Sample/production totals reconciled; DAX evaluated in Desktop/engine.
- Report publication, refresh schedule, and audience permissions checked.
- RLS implemented if required; no reliance on slicer security.

### CI/CD and operations

- Workflow located at a discoverable repository root, with correct project paths.
- Environment credentials/branch restrictions/production reviewers configured.
- PR checks pass without deployment credentials.
- Push deploys correct Terraform environment, not another workspace.
- Live run windows, alerting, rotation, and rollback ownership documented.

## 21. Glossary

| Term | Meaning in this project |
| --- | --- |
| Unity Catalog | Databricks catalog/schema/table/volume governance layer |
| Catalog | Existing top-level data namespace |
| Schema | Dedicated environment namespace created by Terraform |
| Volume | Governed file storage for immutable source batches |
| Bronze | Raw incrementally ingested sales |
| Silver | Cleaned, validated, deduplicated order-level sales |
| Gold | Daily regional order counts and revenue |
| Quarantine | Cleaned rows failing validity rules |
| Auto Loader | Databricks incremental file ingestion via cloudFiles |
| Lakeflow declarative pipeline | Managed graph built from decorated Spark dataset functions |
| MCP | Protocol for standardized tool discovery and invocation |
| Tool-calling model | LLM endpoint returning structured function requests |
| Agent | Code orchestrating model calls and tool results |
| FastAPI | HTTP application framework exposing REST and mounted MCP |
| MLflow ResponsesAgent | Serving adapter with structured text input/output |
| OAuth M2M | Service-principal machine-to-machine authentication |
| HCP Terraform | Shared remote state/locking service in this deployment |
| Terraform plan | Proposed resource changes, inspected before apply |
| TMDL | Text representation of tabular model metadata |
| Power Query / M | Power BI data connection/transformation language |
| DAX | Power BI measure/calculated-table expression language |
| Import mode | Power BI stores a refreshed snapshot of source data |
| RLS | Row-level security; not supplied by this reporting kit |

For shorter commands see [README.md](README.md). For detailed report visual
configuration see [powerbi/README.md](powerbi/README.md).
