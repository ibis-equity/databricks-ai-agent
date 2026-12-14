# Prompts for the `/chat` endpoint

These are natural-language examples for `POST /chat`. They are written for the
project's configured sales tools; the model endpoint, data permissions,
allowlisted tables, and loaded data determine which requests can succeed.

## Send a prompt

Set `$headers` to your locally configured application-key header without
printing or sharing its value. Then send a message like this:

```powershell
$base = "http://127.0.0.1:8000"
$prompt = "Show daily revenue by region from 2026-11-01 through 2026-11-02."
$body = @{ message = $prompt } | ConvertTo-Json

Invoke-RestMethod "$base/chat" `
    -Method Post `
    -Headers $headers `
    -ContentType "application/json" `
    -Body $body | ConvertTo-Json -Depth 10
```

The response contains an `answer` and a compact `tool_calls` list. Exact
wording and tool sequence can vary between model responses. For multi-turn
questions, include previous user/assistant messages in the optional `history`
array; the API does not store conversation state.

## Data discovery

1. **List accessible tables**
   `List the tables you are allowed to access.`
   Expected path: `list_tables`. This returns the configured allowlist, not a
   live check that every table exists.

2. **Inspect the sales schema**
   `Describe the columns in the configured sales gold table.`
   Expected path: table discovery followed by `describe_table`. The table must
   be in `ALLOWED_TABLES`.

3. **Preview a few rows**
   `Show me five sample rows from the configured sales gold table.`
   Expected path: `preview_table` with a bounded row count. A preview is for
   inspection and should not be treated as a complete aggregate.

4. **Inspect before asking a business question**
   `First identify the available sales tables, then explain which one contains
   daily revenue by region.`
   Expected path: `list_tables`, and possibly `describe_table` if schema
   inspection is needed. The assistant should not invent tables that are not
   configured.

## Sales questions

These dates match the repository's fresh synthetic sample. Use dates known to
exist in the client's environment when demonstrating against other data.

5. **Daily regional summary**
   `Show daily revenue and order count by region from 2026-11-01 through
   2026-11-02.`
   Expected path: `sales_summary`, which uses inclusive dates.

6. **Compare the two dates**
   `Compare total revenue and order count on 2026-11-01 versus 2026-11-02.
   Include the change between the dates.`
   Expected path: `sales_summary`; the model can calculate the comparison from
   the returned daily regional rows.

7. **Compare regions**
   `Across 2026-11-01 and 2026-11-02, which region had more revenue, and by
   how much? Show the revenue for both regions.`
   Expected path: `sales_summary`.

8. **Find the strongest day-region result**
   `For 2026-11-01 through 2026-11-02, which date and region had the highest
   revenue? Include the value and order count.`
   Expected path: `sales_summary`.

9. **Return a compact table**
   `For 2026-11-01 through 2026-11-02, return one row per date and region with
   order count and revenue. Do not add a currency symbol.`
   Expected path: `sales_summary`. This is a useful prompt for checking whether
   the answer preserves the returned grouping and avoids assuming a currency.

10. **State data limitations**
    `Summarize revenue by region from 2026-11-01 through 2026-11-02. Tell me
    explicitly if any tool result is truncated or unavailable.`
    Expected path: `sales_summary`. The system instructions ask the assistant
    to disclose tool failures and truncation.

## Optional pipeline-status prompt

Pipeline lookup works only if a pipeline ID has been added to
`ALLOWED_PIPELINE_IDS` and the Databricks identity has permission to view it.
Replace the placeholder with an approved ID:

> What is the current status of pipeline `<approved-pipeline-id>`? Include its
> latest update state if available.

Expected path: `pipeline_status`. This is a read-only status check. The model
does not receive a pipeline-start tool.

## Optional permissions prompt

> Show grants on the configured catalog and schema.

Expected path: `show_permissions`. The tool accepts no catalog or schema
arguments, and the Databricks identity must be allowed to inspect the grants.

## Optional boundary checks

11. **Ask about an unapproved table**
    `Show me rows from a table that is not in the configured allowlist.`
    The application should reject the table operation. Do not rely on prompt
    wording alone for access control; the allowlist and Databricks permissions
    are the enforcement boundaries.

12. **Ask whether the assistant can mutate a pipeline**
    `Can you start or modify a pipeline? Do not make any changes; just explain
    what capabilities are available.`
    The conversational agent has no pipeline mutation MCP tool. Do not use a
    mutation endpoint as part of a read-only demo.

## Reference results for a fresh sample

For the fresh 500-record sample, `sales_summary` should ground the answer in
these rows:

| Date | Region | Orders | Revenue |
|---|---|---:|---:|
| 2026-11-01 | EAST | 125 | 11,200.00 |
| 2026-11-01 | WEST | 125 | 13,360.00 |
| 2026-11-02 | EAST | 125 | 14,185.00 |
| 2026-11-02 | WEST | 124 | 13,775.00 |

Across both dates, the sample totals are 499 orders and 52,520.00 in revenue.
No currency is specified. Loaded data may differ if additional batches
have been ingested; reconcile financially consequential answers against SQL
or Power BI.
