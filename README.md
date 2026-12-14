# Databricks AI Agent

A runnable Python application with a Databricks Unity Gateway model-service agent,
an MLflow `ResponsesAgent` deployment entry point, authenticated FastAPI,
an actual MCP server/client, and Lakeflow bronze/silver/gold data pipelines.
Workspace credentials and resources are not included; deployment is explicit.

For sequential setup and run commands, see
[RUN_INSTRUCTIONS.md](RUN_INSTRUCTIONS.md).

For the business overview and a detailed explanation of the AI implementation,
see [EXECUTIVE_SUMMARY.md](EXECUTIVE_SUMMARY.md).

For a complete explanation of every component, configuration reference,
step-by-step setup/deployment, operations, and troubleshooting, see
[PROJECT_GUIDE.md](PROJECT_GUIDE.md).

For annotated, line-by-line explanations of the Python package modules, see
[docs/modules/README.md](docs/modules/README.md).

For ready-to-send chat examples and optional expected sample results, see
[docs/endpoint-prompts.md](docs/endpoint-prompts.md).

## Architecture

```text
Client -> FastAPI /chat -> Unity Gateway model service
                            | tool calls
                            v
                       MCP client -> /mcp/ -> governed data tools
                                                | SQL Statement Execution API
                                                v
                                           Unity Catalog
Volume JSON -> Auto Loader bronze -> validated silver -> daily regional gold
                                      \-> quarantine

Optional: MLflow ResponsesAgent on Model Serving -> deployed HTTPS MCP server
```

The model never receives a general SQL execution tool. Table identifiers are
validated and allowlisted, values are bound SQL parameters, and query output is
bounded by rows, bytes, and the agent's context budget. The agent has step and
tool-call limits. SQL statements are cancelled on timeout/cancellation.
Pipeline writes are excluded from MCP and the agent.

## Local setup

Requires Python 3.11+, a Unity Catalog-enabled workspace, a SQL warehouse, and
a **Unity Gateway model service that supports tool calling**. `MODEL_ENDPOINT`
is the fully qualified model-service name, for example
`system.ai.gpt-oss-120b`.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"
Copy-Item .env.example .env
# Fill in .env before starting. Generate API_KEY with:
.\.venv\Scripts\python.exe -c "import secrets; print(secrets.token_urlsafe(32))"
.\.venv\Scripts\python.exe -m uvicorn databricks_agent.api:app --host 127.0.0.1 --port 8000
```

Use a Databricks PAT for local development or omit `DATABRICKS_TOKEN` and use
[SDK unified authentication](https://docs.databricks.com/en/dev-tools/auth/index.html)
(OAuth M2M, a configured profile, or Databricks Apps credentials).
The API refuses to start with invalid or missing required settings.
Never put tokens in committed files. `.env` is ignored.

```powershell
$headers = @{ "X-API-Key" = "<your API_KEY>" }
Invoke-RestMethod http://127.0.0.1:8000/health
Invoke-RestMethod http://127.0.0.1:8000/tables -Headers $headers
$body = @{ message = "What is daily revenue by region from 2026-11-01 to 2026-11-02?" } | ConvertTo-Json
Invoke-RestMethod http://127.0.0.1:8000/chat -Method Post -Headers $headers -ContentType application/json -Body $body
```

`/chat` returns `{"answer":"...","tool_calls":[{"name":"sales_summary","succeeded":true}]}`.
Multi-turn callers send previous user/assistant text in the optional `history`
array; no conversation state is stored on the server.

## API and MCP

| Surface | Purpose |
| --- | --- |
| `GET /health` | Public process/lifespan health; does not test workspace connectivity |
| `GET /ready` | Authenticated warehouse-access check; does not test model/MCP readiness |
| `POST /chat` | Tool-calling agent |
| `GET /tables` | Allowlisted table names |
| `GET /tables/{catalog.schema.table}/preview?limit=10` | Bounded data preview |
| `GET /pipelines/{id}` | Allowlisted Lakeflow pipeline status |
| `POST /pipelines/{id}/runs` | Explicit opt-in mutation, requires `{"confirm":true}` |
| `/mcp/` | MCP Streamable HTTP |
| `/docs` | Authenticated OpenAPI UI |

Every surface except `/health` requires `X-API-Key: <API_KEY>`.
`Authorization: Bearer <API_KEY>` is also supported locally. Use `X-API-Key`
behind a gateway that consumes `Authorization`. To browse `/docs`, supply this
header using your authenticated proxy/browser tooling or fetch `/openapi.json`
with an authenticated HTTP client.

MCP tools: `list_tables`, `describe_table`, `preview_table`, `sales_summary`,
`show_permissions`, `pipeline_status`. All are read-only. `sales_summary`
expects the gold table created by the pipeline and ISO dates. Dates are inclusive.
`show_permissions` reports grants on the configured catalog and schema; the
Databricks identity must be allowed to inspect those grants.
`pipeline_status` requires `ALLOWED_PIPELINE_IDS`.
To permit API-triggered pipeline updates, configure both
`ENABLE_PIPELINE_RUNS=true` and a nonempty pipeline allowlist. This can incur
compute charges. Automatic retries are deliberately not applied to mutations.

Connect any MCP host to `http://127.0.0.1:8000/mcp/` with the API-key header.
For stdio, launch the same tools without HTTP:

```powershell
.\.venv\Scripts\python.exe -m databricks_agent.mcp_server
```

Configure the MCP host's working directory and environment so it can resolve
the installed package and credentials. The stdio process relies on the host's
local process boundary; it does not use HTTP authentication.

## Deploy the lakehouse pipeline

Deploy infrastructure with Terraform as described below, then install/configure
the Databricks CLI to upload an immutable batch and explicitly run the refresh
job. Example for the default test schema in the `main` catalog:

```powershell
databricks fs mkdir dbfs:/Volumes/main/ai_agent_test/landing/sales
databricks fs cp .\data\sample_sales.json dbfs:/Volumes/main/ai_agent_test/landing/sales/batch-001.json
$jobId = terraform -chdir=terraform output -raw refresh_job_id
databricks jobs run-now $jobId
```

The deployment uses serverless Lakeflow Spark Declarative Pipelines
(`pyspark.pipelines`), which must be available in your workspace. The upload
principal needs WRITE_VOLUME. Terraform grants the pipeline identity READ_VOLUME
only; uploading input data is a separate operation.

`sales_bronze` incrementally ingests JSON using Auto Loader and retains file/time
provenance. Silver reports individual expectations for order IDs/dates,
customer IDs, regions, positive quantities, nonnegative prices, and valid
revenue; invalid rows are retained in `sales_quarantine`. Exact duplicate
cleaned rows collapse in silver. Conflicting versions of the same immutable
`order_id` fail the update instead of arbitrarily selecting one or
double-counting revenue. This sample is **append-only**, not a CDC pipeline.
Changed orders require a deliberate CDC extension rather than overwriting source files.

The 500-entry synthetic sample preserves the original examples and contains 499
valid orders across 50 customers plus one invalid row for quarantine. It produces gold:

| Date | Region | Orders | Revenue |
| --- | --- | --- | --- |
| 2026-11-01 | EAST | 125 | 11200.00 |
| 2026-11-01 | WEST | 125 | 13360.00 |
| 2026-11-02 | EAST | 125 | 14185.00 |
| 2026-11-02 | WEST | 124 | 13775.00 |

Read the deployed pipeline ID from `terraform -chdir=terraform output pipeline_id` and add it to the
API allowlist if status monitoring or explicit runs are needed.
Use three distinct principals for Terraform provisioning, pipeline execution,
and the read-only agent.

## Power BI sales reporting

`powerbi\` contains an Import-mode sales semantic model, parameterized Databricks
Power Query, 19 DAX measures, a report theme, and DAX verification queries.
It uses order-level `sales_silver` for revenue, orders, units, average order value,
regional share/rank, and month/year comparisons. Follow `powerbi\README.md` to
load `sales-model.tmdl` into a blank Power BI Desktop report, build the dashboard,
and publish with environment-specific credentials. No `.pbix` or published
Power BI workspace is created automatically.

## Deploy FastAPI/MCP

**Databricks Apps:** create an app and attach resources named `sql-warehouse`
(CAN_USE) and `agent-api-key` (secret READ). The app runtime identity also needs
`EXECUTE` on the configured model service, plus `USE CATALOG` on `system` and
`USE SCHEMA` on `system.ai`.
`requirements.txt` installs this project and `app.yaml` starts Uvicorn.
Update catalog/schema/table values in `app.yaml` for your deployment.
The Apps runtime provides `DATABRICKS_HOST` and OAuth credentials.
The internal MCP URL automatically uses `DATABRICKS_APP_PORT` (or port 8000 locally)
unless `MCP_SERVER_URL` is explicitly configured.

Apps also enforce their own OAuth access boundary. External clients need a
Databricks OAuth bearer token **and** this application's `X-API-Key`. Grant
CAN_USE on the app to the calling principal.

Alternatively build the included Dockerfile, supply environment variables at
runtime, and deploy behind a trusted HTTPS reverse proxy:

```powershell
docker build -t databricks-ai-agent .
docker run --rm -p 8000:8000 --env-file .env databricks-ai-agent
```

Container `.env` must use literal environment values, not shell expressions.
Use loopback MCP inside each container. Run one Uvicorn worker per container;
scale with replicas. MCP is stateless. No data or prompts are persisted locally.

## Deploy the agent to Model Serving

Deploy the HTTPS MCP server first. Install the optional serving dependencies and
create Databricks secrets holding the application API key and the deployment
principal's Databricks token. The runtime principal needs `EXECUTE` on the
configured Unity Gateway model service and, for Databricks Apps MCP, `CAN_USE`
on the app. It also needs `USE CATALOG` on `system` and `USE SCHEMA` on
`system.ai`.
The deployment principal also needs permission to register UC models, create or
update serving endpoints, and read the referenced secrets.

```powershell
.\.venv\Scripts\python.exe -m pip install -e ".[serving]"
.\.venv\Scripts\python.exe .\scripts\deploy_agent.py `
  --registered-model main.ai_agent.lakehouse_agent `
  --endpoint lakehouse-agent `
  --mcp-url https://your-app.databricksapps.com/mcp/ `
  --mcp-databricks-auth `
  --model-endpoint system.ai.gpt-oss-120b `
  --warehouse-id your-warehouse-id `
  --secret-scope agent-secrets
```

Omit `--mcp-databricks-auth` for non-Apps HTTPS MCP deployments.
Databricks authentication is only forwarded to explicitly configured
`*.databricksapps.com` URLs. Allow Model Serving network egress to your MCP
server and workspace. The serving environment must support the selected Python
dependencies; this project requires Python 3.11+. Registration may run the
input example against real configured services, so configure `.env` first.
The script waits for the endpoint to become ready and updates existing endpoints.

Query the deployed agent endpoint's `/invocations` with a Databricks bearer token:

```json
{"input":[{"role":"user","content":"Which tables can you access?"}]}
```

The MLflow entry point accepts text user/assistant messages and returns a
ResponsesAgent text output plus tool trace metadata. It does not implement
streaming, images, arbitrary external tool outputs, or server-side conversation memory.

## Permissions and operational boundaries

Agent identity: `USE CATALOG`, `USE SCHEMA`, `SELECT` on allowlisted tables,
`CAN_USE` on the SQL warehouse, `EXECUTE` on the model service, `USE CATALOG`
on `system`, `USE SCHEMA` on `system.ai`, and `CAN_VIEW` on any monitored
pipelines. API mutations additionally require
CAN_RUN on those pipelines. Pipeline identity requires volume READ,
catalog/schema creation/write permissions and Lakeflow execution access.
Use Unity Catalog row filters/column masks for sensitive data; the allowlist is
not a substitute for UC grants. Preview tools return actual selected columns.

The shared API key is service authentication, not per-user authorization.
Databricks requests execute as the configured service identity. Use an
authenticated gateway with per-user policy, rate limits, restricted egress,
secret rotation, and centralized monitoring before exposing this to end users.
Concurrency is capped at eight agent requests per worker, not a distributed rate limit.
Never expose Uvicorn directly to the public internet.
LLM tool responses are explicitly treated as untrusted content, but prompt
injection cannot be eliminated by a prompt alone; actual permissions and the
read-only tool boundary enforce the hard limits.

## Development

### Terraform deployments

`terraform\` owns the dedicated Unity Catalog schema, managed landing volume,
workspace pipeline code, serverless pipeline, refresh job, and associated
permissions. It uses an **existing** workspace/catalog and existing pipeline and
agent service principals. It does not create cloud infrastructure, workspaces,
SQL warehouses, Unity Gateway model services, Apps, secrets, or Model Serving
agents. Their permissions remain external to this deployment.

Provision three **HCP Terraform workspaces** with execution mode **Local**
(not Remote or Agent), one per environment. This deployment runs Terraform in
GitHub Actions and uses HCP only for shared, encrypted, locked state.
Use a narrowly scoped HCP token with access to those workspaces.
Do not attach VCS-driven runs to them. Default schema names are
`ai_agent_test`, `ai_agent_dev`, and `ai_agent_production`; adjust the corresponding
`terraform\environments\*.tfvars` before the first apply.

The deployment OAuth principal requires CREATE_SCHEMA and MANAGE on the existing
catalog, MANAGE on the managed schema, permission to grant USE_CATALOG to the
configured principals, workspace file/pipeline/job creation privileges, and the
`servicePrincipal/user` role on the pipeline identity to set `run_as`. Terraform
also retains CAN_MANAGE for this principal on the managed workspace directory,
pipeline, and job. The pipeline identity must be active in the workspace and
able to use serverless pipelines. Provisioner, pipeline, and agent identities
must differ. Use different application IDs per environment when sharing a
catalog: catalog grants for a principal must not be managed by multiple state
files. Do not run the pipeline as the provisioning identity.

Local deployment (Terraform 1.9+; CI uses 1.15.6):

```powershell
terraform login
$env:DATABRICKS_HOST = "https://your-workspace.cloud.databricks.com"
$env:DATABRICKS_AUTH_TYPE = "oauth-m2m"
$env:DATABRICKS_CLIENT_ID = "<deployment application ID>"
$env:DATABRICKS_CLIENT_SECRET = "<OAuth secret>"
$env:TF_VAR_catalog = "main"
$env:TF_VAR_pipeline_principal_id = "<pipeline application ID>"
$env:TF_VAR_agent_principal_id = "<agent application ID>"
$env:TF_VAR_provisioner_principal_id = $env:DATABRICKS_CLIENT_ID
.\scripts\terraform_deploy.ps1 -Environment test -Organization your-org `
  -WorkspacePrefix databricks-ai-agent -PlanOnly
# Review the printed plan, then rerun without -PlanOnly to plan and apply.
```

The script selects HCP state named `<prefix>-<environment>`, uses the checked-in
provider lock file, waits for state locks, and applies the exact saved plan.
It rejects every resource deletion/replacement and removes temporary backend/
plan files. `prevent_destroy` also protects the schema, volume, and pipeline.
Intentional teardown or replacement requires a separate reviewed manual
procedure; never disable guards merely to resolve a deployment error.
Pause/wait for active pipeline/job runs before changing their code/configuration;
Terraform state locking does not stop Databricks executions.

Grant boundaries: the agent receives SELECT inherited by **all current and future
tables in this dedicated schema**, including bronze and quarantine. Do not place
unrelated or sensitive datasets there without UC row filters/masks and a reviewed
table-level grant design. The application still exposes only its table allowlist.
`databricks_grant` owns privileges for each configured principal/securable pair
without replacing other principals' grants. Pipeline/job/directory ACL resources
are authoritative on their newly managed resources; keep out-of-band ACLs in
Terraform if they must persist. Owners retain ownership permissions.

**Ownership/migration:** `databricks.yml` and `scripts\bootstrap.sql` are retained
as legacy/manual examples, not the CI deployment path. Never use bundles and
Terraform to manage the same resources or tables. If resources already exist,
either use new isolated schemas or migrate their ownership/state explicitly
before applying. Import an existing schema with
`terraform -chdir=terraform import databricks_schema.agent main.ai_agent_test`
and a volume with
`terraform -chdir=terraform import databricks_volume.landing main.ai_agent_test.landing`
after initializing the intended backend and setting the required variables.
Supply the environment's `-var-file=environments\test.tfvars` (or the selected
environment) before the resource address in import commands. Pipelines/jobs also
require import by ID, matching configuration, and removal from bundle management;
do not deploy a second pipeline targeting existing pipeline-owned tables.
Review a no-replacement plan before completing any migration.

After applying, use Terraform outputs `source_path`, `pipeline_id`,
`refresh_job_id`, and `allowed_tables` to configure the API/App. Tables are created
only when the pipeline runs, not by `terraform apply`.

### GitHub Actions

The workflow is stored at the Git repository root in
`.github\workflows\databricks-deploy.yml` and uses repository-root-relative paths.

| Push branch | GitHub environment | Terraform variable file |
| --- | --- | --- |
| `test` | `test` | `environments/test.tfvars` |
| `dev` | `dev` | `environments/dev.tfvars` |
| `main` | `production` | `environments/production.tfvars` |

Pushes that change this project or the workflow run lint, formatting, dependency
checks, the full unit/MCP/MLflow/Spark suite, Terraform formatting/validation,
and mocked infrastructure tests, then **plan/apply Terraform** if all checks pass.
Pull requests targeting these branches run the same
checks but never receive deployment credentials or deploy resources.
This workflow does not deploy the FastAPI app or Model Serving agent and does
not run the data pipeline after deployment.

Create GitHub environments named `test`, `dev`, and `production` under repository
**Settings > Environments**. Configure these settings separately in each:

| Type | Name | Value |
| --- | --- | --- |
| Variable | `DATABRICKS_HOST` | HTTPS workspace origin |
| Variable | `DATABRICKS_CATALOG` | Existing catalog for that environment |
| Variable | `DATABRICKS_PIPELINE_PRINCIPAL_ID` | Existing pipeline application ID |
| Variable | `DATABRICKS_AGENT_PRINCIPAL_ID` | Existing read-only agent application ID |
| Variable | `HCP_TERRAFORM_ORGANIZATION` | HCP organization name |
| Variable | `HCP_TERRAFORM_WORKSPACE_PREFIX` | e.g. `databricks-ai-agent` |
| Secret | `DATABRICKS_CLIENT_ID` | Deployment service principal application ID |
| Secret | `DATABRICKS_CLIENT_SECRET` | Deployment service principal OAuth secret |
| Secret | `HCP_TERRAFORM_TOKEN` | Token authorized for the environment's HCP state |

The workflow also passes `DATABRICKS_CLIENT_ID` as
`TF_VAR_provisioner_principal_id`; no separate GitHub variable is needed.
Use separate schemas/source volumes (and preferably workspaces/service
principals) for each environment. The workflow requires all settings rather than
silently using the sample's `main.ai_agent` defaults. Provision the catalog,
identities and HCP workspaces before the first deployment; Terraform creates
schemas/volumes/grants. OAuth M2M authenticates the provider.

Restrict each environment to its mapped branch. Configure **required reviewers**
and prevent self-review on `production` so `main` pushes wait for approval before
accessing secrets or deploying. Approval is a GitHub repository setting, not
something a workflow can enforce by itself. Also protect `main` with required
pull-request checks/reviews.

Deployments are serialized per environment without cancelling an in-progress
deployment. GitHub concurrency may replace older pending runs with the latest
one. HCP state locks also serialize local and CI operations. Deletions and
replacements are blocked. Promote the same reviewed changes through
`test`, `dev`, and `main` using pull requests.

```powershell
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\ruff.exe check .
```

Optional local Spark transformation checks require Java 17+:

```powershell
.\.venv\Scripts\python.exe -m pip install -e ".[dev,pipeline-test]"
.\.venv\Scripts\python.exe -m pytest -q tests\test_pipeline.py
```

The suite exercises authentication, allowlists, parameter binding, SQL polling/
cancellation, agent budgets/errors, and a real local HTTP round trip through
FastAPI -> model mock -> MCP client/server -> workspace mock. It does not contact
Databricks. Optional Spark checks validate the sample aggregates, quarantine,
and duplicate handling; managed Lakeflow expectations are still enforced by
Databricks. Pipeline execution, UC permissions, bundle deployment, and live
model compatibility must also be verified in your target workspace.
