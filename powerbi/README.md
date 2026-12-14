# Sales reporting with Power BI and DAX

This is an **Import-mode semantic model and report build kit**, not a prebuilt
`.pbix`/`.pbit` or published report. It provides a Power BI Desktop TMDL script,
Power Query connection parameters, 19 DAX measures, a star schema, theme, and
validation queries. Build the report visuals in Desktop using the mappings below.
Power BI Desktop and a working Databricks SQL warehouse are required to refresh
the model and execute its DAX; those runtime steps are not performed by CI.

## Load the model

1. Deploy and run the sales pipeline. `sales_silver` must exist and contain
   validated order rows. Use `terraform output schema` to identify the schema.
2. Open a **new blank** report in current Power BI Desktop. Disable automatic
   date/time under **Options > Current file > Data Load > Auto date/time**.
3. Open **TMDL view**, paste `sales-model.tmdl`, and change the four parameter
   defaults at the top: `pServerHostname`, `pHttpPath`, `pCatalog`, `pSchema`.
   Hostname has **no** `https://` prefix; HTTP path is copied from the warehouse's
   **Connection details**, not the workspace URL or an API invocation path.
4. Apply the script. It creates/replaces `Sales`, `Calendar`, `Region`, parameters,
   and relationships; do not apply it to an existing model with objects of those
   names unless you intend to replace them and their measures.
5. Refresh. Configure credentials via **Data source settings** or the Databricks
   connector prompt, not in TMDL/M code. Use the supported Databricks connector
   authentication for your cloud (OAuth/client credentials where available).
   If the connector name/driver differs, create a connection through **Get Data >
   Databricks** and use its generated navigation expression in the Sales partition.
6. Under **Table tools**, mark `Calendar` as the date table using `Calendar[Date]`.
   Check both relationships are active, single direction, one-to-many from
   dimensions to Sales. `Calendar[Date]` is unique and continuous.
7. Import `theme.json` via **View > Themes > Browse for themes**.
   Save the report and build the pages below.

The script changes model metadata only. Refresh is required to import data and
populate calculated dimensions. For later parameter changes, use **Transform
data > Edit parameters** and refresh the entire model.

| Environment | Default schema | Data source |
| --- | --- | --- |
| test | `ai_agent_test` | `<catalog>.<schema>.sales_silver` |
| dev | `ai_agent_dev` | `<catalog>.<schema>.sales_silver` |
| production | `ai_agent_production` | `<catalog>.<schema>.sales_silver` |

For an existing bundle/manual deployment, set the schema to its actual name
(e.g. `ai_agent`) rather than the Terraform defaults.

## Model and metric definitions

```text
Calendar[Date]  1 -> * Sales[Order Date]
Region[Region]  1 -> * Sales[Region]
```

`Sales` imports only seven silver columns: order ID/date, customer ID, region,
quantity, unit price, revenue. `_order_versions` is intentionally omitted.
The immutable-order pipeline enforces **one row per order**; the source is not
an order-line table. If source grain changes, redesign Orders/AOV before loading.
Use dimensions for all slicers/axes; raw fact columns are hidden to avoid implicit
measures and conflicting time/region filters. All relationships are single
direction. No bidirectional filters or many-to-many relationships are needed.

| Measure | DAX definition / interpretation |
| --- | --- |
| Revenue | `SUM(Sales[Revenue Amount])` |
| Orders | `COUNTROWS(Sales)` |
| Units | `SUM(Sales[Quantity])` |
| Customers | `DISTINCTCOUNT(Sales[Customer ID])` |
| Average Order Value | `DIVIDE([Revenue], [Orders])` |
| Units per Order | `DIVIDE([Units], [Orders])` |
| Revenue per Unit | `DIVIDE([Revenue], [Units])` |
| Revenue MTD / YTD | Calendar month/year-to-date through the current date context |
| Revenue Previous Month / Year | Revenue for the date selection shifted by one month/year |
| Revenue MoM % / YoY % | `(current - previous) / previous`; blank if current/prior absent or prior zero |
| Orders Previous Year / YoY % | Same prior-year comparison for order counts |
| Revenue Share of Selected Regions | Revenue / revenue of all slicer-selected regions, preserving date filters |
| Region Revenue Rank | Dense revenue rank among selected regions; tied regions have the same rank |
| First / Last Order Date | Coverage of imported orders within the current filter context |

Revenue is the existing `quantity * unit_price` field: it does **not** include
discounts, tax, refunds, margins, or exchange-rate conversion. All source amounts
must use a single business currency; formats intentionally omit a currency symbol.
Power Query uses fixed decimal (`Currency.Type`) and the model uses `decimal`,
retaining four decimal places. Values exceeding fixed-decimal range
(approximately +/-922 trillion) are unsupported and should fail refresh rather
than be converted to floating point. This is a reporting limit, not a pipeline limit.

Date dimensions span complete years from the year before the first loaded order
to the last loaded order's year. For an empty source they cover the prior/current
year, while sales metrics remain blank. The calendar does not extend to today's
year for old nonempty data; the report describes loaded data, not assumed live data.
The calendar is Gregorian, not a fiscal calendar.

**Comparison rules:** use a single month for MoM cards and a single year/month
or contiguous date range for YoY. `DATEADD`/`SAMEPERIODLASTYEAR` shift the actual
selected calendar window and follow standard DAX month-end/leap-year behavior.
They are not automatically matched elapsed-day MTD/YTD comparisons. A partial
month versus a complete prior month can mislead; label date selections explicitly.
Do not allow disjoint date selections for comparison cards. Do not combine a
month slicer with an incompatible date-range selection. Missing comparison data
is blank, never a fabricated -100% or 0% growth.

## Dashboard build guide

Use a 16:9 page, a white background, and the supplied theme. Revenue formats have
two decimals, percentages one, and counts no decimals. Add accessible titles,
units, and tooltips. Use **explicit measures**, not default column sums.
Do not enable "Show items with no data" on the regional rank visual.

### Executive overview

| Visual | Fields / setup |
| --- | --- |
| Slicers | `Calendar[Year Month]` single-select; `Region[Region]` multi-select |
| KPI cards | Revenue, Orders, Units, Average Order Value |
| Comparison cards | Revenue MoM %, Revenue YoY %; show blank as "No baseline", not zero |
| Daily line chart | X: `Calendar[Date]` continuous; Y: Revenue |
| Regional bar chart | Y: `Region[Region]`; X: Revenue; sort Revenue descending |
| Coverage cards | First Order Date, Last Order Date |

Sync the region slicer across pages. Show the selected month and "Imported sales;
last order date is data coverage, not refresh time" in a subtitle. Tooltips on
revenue charts: Orders, Units, Average Order Value. Do not use the current-month
relative-date filter with the November 2026 sample unless that month is selected.

### Regional performance

| Visual | Fields / setup |
| --- | --- |
| Slicers | `Calendar[Date]` between; `Region[Region]` multi-select |
| Matrix | Rows: Region; values: Revenue, Orders, Units, Customers, AOV, Revenue Share of Selected Regions, Region Revenue Rank |
| Clustered column chart | X: `Calendar[Year Month]`; Y: Revenue; legend: Region |
| Bar chart | Y: Region; X: Average Order Value; tooltip Orders, Revenue |

Region share totals to 100% for selected regions when revenue is nonzero.
Customer counts are **non-additive** across regions/time: a repeat customer counts
once at total level, even if they appear in multiple rows. AOV is recomputed as a
ratio at totals, never averaged from regional AOVs. Rank is blank at grand total.

### Monthly and yearly trends

| Visual | Fields / setup |
| --- | --- |
| Slicer | `Calendar[Year]` single-select; Region multi-select |
| Line chart | X: `Calendar[Year Month]`; Y: Revenue, Revenue Previous Year |
| Matrix | Rows: Year Month; values: Revenue, Revenue Previous Month, Revenue MoM %, Revenue Previous Year, Revenue YoY %, Orders, Orders YoY % |
| YTD chart | X: `Calendar[Date]`; Y: Revenue YTD |

`Year Month` is sorted by numeric `Year Month Sort`; Month by Month Number.
Never use an unqualified month name on a multi-year axis. Keep comparison cards
on the executive single-month page; trend matrix comparisons are evaluated per row.

## Verify the report

Run each `EVALUATE` block in `validation.dax` in Desktop **DAX query view**.
The blocks check headline and regional measures, time intelligence, invalid rows,
duplicate order IDs, date/region dimension coverage, and monthly trends. DAX queries
do not inherit report page slicers; add filters explicitly in the query when needed.

| Context | Revenue | Orders | Units | AOV |
| --- | --- | --- | --- | --- |
| All sample orders | 52520.00 | 499 | 1492 | 105.25 |
| EAST | 25385.00 | 250 | 749 | 101.54 |
| WEST | 27135.00 | 249 | 743 | 108.98 |
| 2026-11-02 | 27960.00 | 249 | 744 | 112.29 |

The first query's synthetic sample totals apply only when the provided 500-entry
sample is loaded; the other checks evaluate the data currently in the model. The
synthetic file contains 500 entries: 499 valid orders and one invalid example.
Customers total is 50. EAST share is 48.33% (rank 2); WEST share is 51.67% (rank 1).
On November 2, Revenue MTD/YTD are 52520. With no October 2026 or 2025 orders,
MoM/YoY baseline and growth values are blank. The invalid source row must not
appear. Add historical validated batches to exercise nonblank comparisons.

Also verify region slicers recompute denominator/rank, a zero-prior-revenue case
produces blank growth, totals recompute AOV, and refresh updates both dimensions.
The model's metadata is parsable TMDL, but DAX/connector evaluation still requires
Desktop or a reachable tabular engine; Python tests do not execute DAX.

## Publish and refresh

Publish separately to test/dev/production Power BI workspaces and configure each
semantic model's parameters and source credentials for its matching Databricks
environment. Do not reuse test connection settings in production.
The reporting identity needs CAN_USE on the SQL warehouse, USE_CATALOG,
USE_SCHEMA, and SELECT on sales_silver. Terraform does not provision Power BI
workspaces, credentials, licenses, or warehouse grants.

Schedule semantic-model refresh **after** successful pipeline updates. This kit
does not automatically call the Power BI refresh API. Use the Service refresh
history to monitor failures; private-network workspaces may require a supported
gateway/network setup. Confirm licensing and capacity limits for your organization.
Import mode stores a snapshot and makes it available to report viewers: UC
filters/masks are evaluated as the refresh identity, not each report viewer.
No RLS is included. For region-restricted audiences, implement and test Power BI
RLS before distribution; a slicer is not a security boundary.

## Maintain the source model

`model\` is the canonical TMDL folder. `sales-model.tmdl` is its generated
Desktop script (tables, parameters, relationships only; it does not replace the
entire Model object or change unrelated metadata).

```powershell
.\.venv\Scripts\python.exe .\scripts\build_powerbi_model.py
.\.venv\Scripts\python.exe .\scripts\build_powerbi_model.py --check
```

The script is generated without credentials or report data. Do not edit the
generated file directly. Reapplying replaces the three tables and their child
objects, so persist any custom measures in the source files first.
