# Step-by-step run instructions

These instructions use Windows PowerShell. Commands assume you are in the
project root. Replace placeholders with your own values; never commit secrets.

## 1. Open the project

```powershell
Set-Location C:\path\to\databrick_ai_agent
```

Confirm that this directory contains `pyproject.toml`, `main.py`, and `src`.

## 2. Check prerequisites

```powershell
python --version
```

Use Python 3.11 or later; Python 3.12 matches the CI/container configuration.

For live operation, you also need:

- A Unity Catalog-enabled Databricks workspace and an existing catalog.
- A SQL warehouse.
- A Unity Gateway model service that supports tool calling, such as
  `system.ai.gpt-oss-120b`.
- Credentials authorized to query the warehouse, tables, and Unity Gateway model service.
- Successfully populated sales tables for data questions.

The application does not create these prerequisites when it starts.

## 3. Create a virtual environment and install

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"
```

If `.venv` already exists, use its Python executable rather than recreating it.
Virtual-environment activation is not required for these commands.

## 4. Run local tests without workspace credentials

```powershell
.\.venv\Scripts\python.exe -m pytest -q
```

These tests use mocked Databricks responses; they do not prove live workspace
connectivity. Optional MLflow/Spark tests are skipped when dependencies are absent.

To include all optional tests, install Java 17+ and run:

```powershell
.\.venv\Scripts\python.exe -m pip install -e ".[dev,serving,pipeline-test]"
.\.venv\Scripts\python.exe -m pytest -q
```

If you only want local verification, you can stop here. Live chat requires the
remaining configuration and Databricks resources.

## 5. Prepare the data infrastructure

**If your sales pipeline and tables already exist**, skip to step 7 and use their
actual catalog/schema names.

Otherwise, use Terraform. Install Terraform 1.9+ (below 2.0) and the Databricks CLI.
Create an HCP Terraform workspace named `databricks-ai-agent-test` under your
organization, with execution mode **Local**.

You need existing provisioning, pipeline, and agent service principals. All
three application IDs must differ. The provisioning identity needs permission
to create the resources, manage grants, retain `CAN_MANAGE` on the managed
workspace directory, pipeline, and job, and assign the pipeline run-as identity.
See `PROJECT_GUIDE.md`, sections 4 and 7, for the complete permissions.

Configure provisioning credentials in this terminal:

```powershell
terraform login

$env:DATABRICKS_HOST = "https://<workspace-host>"
$env:DATABRICKS_AUTH_TYPE = "oauth-m2m"
$env:DATABRICKS_CLIENT_ID = "<provisioning-application-id>"
$env:DATABRICKS_CLIENT_SECRET = "<provisioning-oauth-secret>"
$env:TF_VAR_catalog = "main"
$env:TF_VAR_pipeline_principal_id = "<pipeline-application-uuid>"
$env:TF_VAR_agent_principal_id = "<agent-application-uuid>"
$env:TF_VAR_provisioner_principal_id = $env:DATABRICKS_CLIENT_ID
```

Preview the test deployment:

```powershell
.\scripts\terraform_deploy.ps1 `
    -Environment test `
    -Organization <hcp-organization> `
    -WorkspacePrefix databricks-ai-agent `
    -PlanOnly
```

Review the printed plan, then deploy:

```powershell
.\scripts\terraform_deploy.ps1 `
    -Environment test `
    -Organization <hcp-organization> `
    -WorkspacePrefix databricks-ai-agent

terraform -chdir=terraform output
```

This provisions the schema, volume, pipeline code, pipeline, job, and permissions.
It does not run the pipeline or create the data tables until execution succeeds.
Do not also deploy `databricks.yml` against the same resources.

## 6. Upload the sample and run the pipeline

Use a Databricks CLI identity authorized to write the volume and run the job.
If the current provisioning identity lacks those permissions, switch to an
approved upload/operator identity before these commands.

```powershell
$sourcePath = terraform -chdir=terraform output -raw source_path
$jobId = terraform -chdir=terraform output -raw refresh_job_id

databricks fs mkdir "dbfs:$sourcePath"
databricks fs cp .\data\sample_sales.json "dbfs:$sourcePath/batch-001.json"
databricks jobs run-now $jobId
```

Check each command's output before proceeding. Wait for successful completion in
Databricks Jobs/Pipelines; acceptance of a run is not proof of completion.

Use a new immutable filename for genuinely new batches. Do not overwrite
previously ingested input. The supplied file contains 500 entries: 499 valid orders
and one invalid example. If an earlier sample is already loaded, do not overwrite
its file; review the migration and duplicate behavior before loading the expanded
sample under a new name.

For a fresh deployment using only this sample, verify in the SQL editor:

```sql
SELECT COUNT(*) AS valid_orders FROM main.ai_agent_test.sales_silver;
SELECT COUNT(*) AS invalid_rows FROM main.ai_agent_test.sales_quarantine;
SELECT SUM(revenue) AS revenue FROM main.ai_agent_test.sales_gold;
```

Expected results: `499`, `1`, and `52520.00`. Other loaded data changes those totals.

## 7. Create the application configuration

Open a **new PowerShell terminal** in the project directory. This avoids
accidentally running the API with provisioning credentials from step 5.
Do not use provisioning credentials as the normal API identity.

Create `.env` only if it does not already exist:

```powershell
if (-not (Test-Path -LiteralPath .env)) {
    Copy-Item .env.example .env
}
```

Generate an application API key:

```powershell
.\.venv\Scripts\python.exe -c "import secrets; print(secrets.token_urlsafe(32))"
```

Edit `.env` with a text editor. For the default Terraform test schema:

```dotenv
DATABRICKS_HOST=https://your-workspace.cloud.databricks.com
DATABRICKS_TOKEN=<agent-databricks-token>
SQL_WAREHOUSE_ID=<warehouse-id>
MODEL_ENDPOINT=system.ai.gpt-oss-120b
CATALOG=main
SCHEMA_NAME=ai_agent_test
ALLOWED_TABLES=["main.ai_agent_test.sales_gold","main.ai_agent_test.sales_silver"]
API_KEY=<generated-application-key>
MCP_SERVER_URL=http://127.0.0.1:8000/mcp/
MCP_DATABRICKS_AUTH=false
ENABLE_PIPELINE_RUNS=false
ALLOWED_PIPELINE_IDS=[]
```

Important:

- `DATABRICKS_TOKEN` authenticates to Databricks; `API_KEY` authenticates to this app.
- `MODEL_ENDPOINT` is a Unity Gateway model-service name, not the optional deployed agent endpoint.
- Use actual catalog/schema names if different from the example.
- The agent identity needs SQL warehouse `CAN_USE`, `EXECUTE` on the model
  service, `USE CATALOG` on `system`, `USE SCHEMA` on `system.ai`, and
  appropriate UC read permissions.
- Environment variables override matching `.env` values.
- Keep `.env` local; it is ignored by Git.

For SDK-supported OAuth authentication instead of a PAT, leave
`DATABRICKS_TOKEN` empty and configure the intended agent identity:

```powershell
$env:DATABRICKS_AUTH_TYPE = "oauth-m2m"
$env:DATABRICKS_HOST = "https://<workspace-host>"
$env:DATABRICKS_CLIENT_ID = "<agent-application-id>"
$env:DATABRICKS_CLIENT_SECRET = "<agent-oauth-secret>"
```

## 8. Start FastAPI and MCP

```powershell
.\.venv\Scripts\python.exe -m uvicorn databricks_agent.api:app `
    --host 127.0.0.1 `
    --port 8000
```

Leave this terminal running. This command starts the REST API and its mounted MCP
server at `http://127.0.0.1:8000/mcp/`.

Alternatively, run:

```powershell
.\.venv\Scripts\python.exe main.py
```

If choosing another port, update `MCP_SERVER_URL` to match before starting.

## 9. Verify the running API

Open another PowerShell terminal:

```powershell
$base = "http://127.0.0.1:8000"
$headers = @{ "X-API-Key" = "<same-API_KEY-from-.env>" }

Invoke-RestMethod "$base/health"
Invoke-RestMethod "$base/ready" -Headers $headers
Invoke-RestMethod "$base/tables" -Headers $headers
```

Expected health response: `{"status":"ok"}`.

`/health` checks the process only. `/ready` checks warehouse metadata access, not
successful model invocation or table queries. `/tables` returns configured names,
not a live existence check.

Verify actual data:

```powershell
Invoke-RestMethod `
    "$base/tables/main.ai_agent_test.sales_gold/preview?limit=10" `
    -Headers $headers | ConvertTo-Json -Depth 10
```

## 10. Ask the AI a question

```powershell
$body = @{
    message = "Show daily revenue by region from 2026-11-01 through 2026-11-02."
} | ConvertTo-Json

Invoke-RestMethod "$base/chat" `
    -Method Post `
    -Headers $headers `
    -ContentType "application/json" `
    -Body $body | ConvertTo-Json -Depth 10
```

The response contains `answer` and `tool_calls`. The exact wording and tool
sequence can vary. For a fresh 500-entry sample, total revenue is 52520.00:
EAST 25385.00 and WEST 27135.00.

The model does not have arbitrary SQL access or a pipeline-start tool. Verify
financially consequential conclusions against SQL or Power BI.

## 11. Optional: inspect a pipeline

Add its Terraform `pipeline_id` output to `.env`, then restart the API:

```dotenv
ALLOWED_PIPELINE_IDS=["<pipeline-id>"]
```

```powershell
Invoke-RestMethod "$base/pipelines/<pipeline-id>" -Headers $headers
```

The configured identity needs CAN_VIEW. Keep `ENABLE_PIPELINE_RUNS=false` for
normal read-only operation.

## 12. Optional: run MCP over stdio

For an MCP host that launches a local subprocess:

```powershell
.\.venv\Scripts\python.exe -m databricks_agent.mcp_server
```

Configure the host's working directory and environment so `.env` is found.
This is a protocol process, not an interactive chat terminal. It may wait silently
for MCP messages. The AI API normally uses the HTTP MCP server from step 8.

## 13. Optional: open Power BI reporting

1. Open a blank report in current Power BI Desktop.
2. Open TMDL view and paste `powerbi\sales-model.tmdl`.
3. Set the hostname, warehouse HTTP path, catalog, and schema parameters.
4. Apply, refresh, and configure protected connector credentials.
5. Mark Calendar as the date table using Calendar[Date].
6. Import `powerbi\theme.json`.
7. Build visuals and run `powerbi\validation.dax`.

See `powerbi\README.md` for the detailed visual mappings and DAX interpretation.
This does not create or publish a `.pbix` automatically.
[data](data)
## 14. Stop and restart

Press `Ctrl+C` in the Uvicorn terminal to stop the API/MCP service.
After changing `.env`, restart with the command from step 8.
Stopping the local API does not stop Databricks compute or remove infrastructure.

## Common problems

| Problem | Check |
| --- | --- |
| Missing Python package | Use the same `.venv` Python used for installation |
| Missing settings | Start from the project root and configure `.env` |
| 401 response | Send the same application key using `X-API-Key` |
| Wrong identity | Environment settings override `.env`; use a clean terminal |
| Table missing | Deploy and successfully execute the pipeline; verify schema |
| Chat fails but health passes | Verify model tool support, MCP URL, warehouse/UC access |
| Port already in use | Select another port and update MCP_SERVER_URL |
| Terraform backend error | Select the correct HCP organization/workspace using the deployment script |
| Spark tests skipped/fail | Install optional dependencies and Java 17+ |
| Power BI comparisons blank | The sample has no prior-month/year data |

For full architecture, Apps/container/Model Serving deployment, CI/CD setup,
permissions, and troubleshooting, see `PROJECT_GUIDE.md`.
