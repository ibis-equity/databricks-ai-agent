# `pipelines/sales.py` line-by-line explanation

This page explains each nonblank source line in `pipelines/sales.py`. The file
defines a Databricks Lakeflow pipeline that ingests immutable sales JSON files,
validates and deduplicates orders, retains invalid rows for investigation, and
builds daily regional aggregates.

## Imports and input schema

| Line | Explanation |
|---|---|
| 1 | The module docstring says the pipeline runs on Databricks, not on the API host. |
| 3 | Imports the Lakeflow pipeline API as `dp`; its decorators define tables, materialized views, and expectations. |
| 4 | Imports Spark's `Window` helper, used to count versions of each order. |
| 5 | Imports Spark SQL functions under the short alias `F`. |
| 7–10 | Declares the schema for input JSON records: IDs and date are strings, quantity is an integer, and unit price is a decimal with two fractional digits. |

## Cleaning and data expectations

| Line | Explanation |
|---|---|
| 13 | Defines `clean_sales`, which transforms a Spark DataFrame. |
| 14 | Starts a new DataFrame selection containing normalized fields and a derived revenue field. |
| 15 | Trims whitespace from `order_id`. |
| 16 | Attempts to parse `order_date` as a date. `try_cast` returns null for an unparseable value instead of raising a cast error. |
| 17 | Trims whitespace from `customer_id`. |
| 18 | Trims whitespace from `region` and converts it to uppercase, normalizing values such as `east` to `EAST`. |
| 19 | Keeps the `quantity` column unchanged. |
| 20 | Keeps the `unit_price` column unchanged. |
| 21 | Multiplies quantity by unit price, casts the result to a decimal with precision 28 and scale 2, and names it `revenue`. |
| 22 | Closes the selection and returns the cleaned DataFrame. |
| 25 | Starts the dictionary of data-quality expectations. Each key is a metric name and each value is a Spark SQL boolean expression. |
| 26 | Requires an order ID that is neither null nor empty. |
| 27 | Requires a successfully parsed order date. |
| 28 | Requires a customer ID that is neither null nor empty. |
| 29 | Requires a region that is neither null nor empty. |
| 30 | Requires quantity to be present and greater than zero. |
| 31 | Requires unit price to be present and nonnegative. |
| 32 | Requires the computed revenue to be non-null. |
| 33 | Closes the expectation dictionary. |
| 34 | Joins all expectation expressions with `AND`. The resulting SQL condition is true only when every quality rule passes. It is reused by the quarantine view and tests. |

## Bronze streaming table

| Line | Explanation |
|---|---|
| 37 | Registers the following function as the `sales_bronze` streaming table and documents its append-only input and provenance fields. |
| 38 | Defines the function that builds the bronze table. |
| 39 | Starts the DataFrame expression returned by the function. |
| 40 | Creates a streaming Auto Loader read using the `cloudFiles` source. The `spark` object is supplied by the Databricks pipeline runtime; `noqa` prevents the local linter from treating it as an undefined name. |
| 41 | Configures Auto Loader to read JSON files. |
| 42 | Uses rescue-mode schema evolution so unexpected fields are captured as rescued data rather than causing the stream to fail on schema changes. |
| 43 | Applies the explicit `SOURCE_SCHEMA` defined above. |
| 44 | Loads data from the `sales.source_path` pipeline configuration value. |
| 45 | Starts a selection that keeps the source record and adds ingestion metadata. |
| 46 | Retains all columns from the input record. |
| 47 | Adds the source file path as `_source_file`, allowing records to be traced to an input file. |
| 48 | Adds the processing timestamp as `_ingested_at`. |
| 49–50 | Close the selection and returned expression. |

## Quarantine view

| Line | Explanation |
|---|---|
| 53 | Registers the function as the `sales_quarantine` materialized view. |
| 54 | Defines the view-building function. |
| 55 | Reads the bronze table and applies the same normalization as silver. |
| 56 | Keeps rows that fail at least one combined expectation. `coalesce(..., false)` treats a null condition as a failure, and `~` negates the valid-row condition. |

## Silver validated and deduplicated view

| Line | Explanation |
|---|---|
| 59 | Registers `sales_silver` as a materialized view. |
| 60 | Drops rows that fail the order-ID expectation and records the named expectation metric. |
| 61 | Drops rows that fail the order-date expectation and records its metric. |
| 62 | Drops rows that fail the customer-ID expectation and records its metric. |
| 63 | Drops rows that fail the region expectation and records its metric. |
| 64 | Drops rows that fail the positive-quantity expectation and records its metric. |
| 65 | Drops rows that fail the nonnegative-price expectation and records its metric. |
| 66 | Drops rows that fail the non-null-revenue expectation and records its metric. |
| 67 | Fails the pipeline update if `_order_versions` is not exactly one, preventing conflicting records for the same order ID from being silently selected or double-counted. |
| 68 | Defines the silver-view function. |
| 69 | Reads bronze and applies the cleaning transformations. |
| 70 | Removes exact duplicate cleaned rows, then starts adding a helper column named `_order_versions`. |
| 71 | Counts rows within each `order_id` window. Exact duplicates have already been collapsed; distinct versions of an ID remain and receive a count greater than one. |
| 72 | Closes and returns the resulting DataFrame. |

The expectations on lines 60–66 drop invalid rows from silver while Lakeflow
records a separate metric for each rule. The combined `VALID_SALE` expression
also identifies invalid rows for quarantine. Exact duplicates are collapsed;
conflicting versions of one order ID fail the pipeline through `unique_order`.

## Gold daily regional aggregates

| Line | Explanation |
|---|---|
| 75 | Registers `sales_gold` as a materialized view. |
| 76 | Defines the gold-view function. |
| 77 | Starts the DataFrame expression returned by the function. |
| 78 | Reads validated records from `sales_silver`. |
| 79 | Groups records by order date and normalized region. |
| 80 | Counts rows as `order_count` and sums `revenue` for each date-region group. |
| 81 | Closes the aggregation and returned expression. |
