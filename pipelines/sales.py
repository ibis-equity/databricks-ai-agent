"""Lakeflow Spark Declarative Pipeline; runs on Databricks, not the API host."""

from pyspark import pipelines as dp
from pyspark.sql import Window
from pyspark.sql import functions as F

SOURCE_SCHEMA = """
order_id STRING, order_date STRING, customer_id STRING,
region STRING, quantity INT, unit_price DECIMAL(18,2)
"""


def clean_sales(frame):
    return frame.select(
        F.trim("order_id").alias("order_id"),
        F.to_date(F.expr("try_cast(order_date AS DATE)")).alias("order_date"),
        F.trim("customer_id").alias("customer_id"),
        F.upper(F.trim("region")).alias("region"),
        F.col("quantity"),
        F.col("unit_price"),
        (F.col("quantity") * F.col("unit_price")).cast("decimal(28,2)").alias("revenue"),
    )


SALE_EXPECTATIONS = {
    "valid_order_id": "order_id IS NOT NULL AND order_id <> ''",
    "valid_order_date": "order_date IS NOT NULL",
    "valid_customer_id": "customer_id IS NOT NULL AND customer_id <> ''",
    "valid_region": "region IS NOT NULL AND region <> ''",
    "positive_quantity": "quantity IS NOT NULL AND quantity > 0",
    "nonnegative_unit_price": "unit_price IS NOT NULL AND unit_price >= 0",
    "valid_revenue": "revenue IS NOT NULL",
}
VALID_SALE = " AND ".join(SALE_EXPECTATIONS.values())


@dp.table(name="sales_bronze", comment="Raw append-only sales with ingestion provenance")
def sales_bronze():
    return (
        spark.readStream.format("cloudFiles")  # noqa: F821
        .option("cloudFiles.format", "json")
        .option("cloudFiles.schemaEvolutionMode", "rescue")
        .schema(SOURCE_SCHEMA)
        .load(spark.conf.get("sales.source_path"))  # noqa: F821
        .select(
            "*",
            F.col("_metadata.file_path").alias("_source_file"),
            F.current_timestamp().alias("_ingested_at"),
        )
    )


@dp.materialized_view(name="sales_quarantine", comment="Invalid sales retained for investigation")
def sales_quarantine():
    cleaned = clean_sales(spark.read.table("sales_bronze"))  # noqa: F821
    return cleaned.filter(~F.coalesce(F.expr(VALID_SALE), F.lit(False)))


@dp.materialized_view(name="sales_silver", comment="Validated and deduplicated sales")
@dp.expect_or_drop("valid_order_id", SALE_EXPECTATIONS["valid_order_id"])
@dp.expect_or_drop("valid_order_date", SALE_EXPECTATIONS["valid_order_date"])
@dp.expect_or_drop("valid_customer_id", SALE_EXPECTATIONS["valid_customer_id"])
@dp.expect_or_drop("valid_region", SALE_EXPECTATIONS["valid_region"])
@dp.expect_or_drop("positive_quantity", SALE_EXPECTATIONS["positive_quantity"])
@dp.expect_or_drop("nonnegative_unit_price", SALE_EXPECTATIONS["nonnegative_unit_price"])
@dp.expect_or_drop("valid_revenue", SALE_EXPECTATIONS["valid_revenue"])
@dp.expect_or_fail("unique_order", "_order_versions = 1")
def sales_silver():
    cleaned = clean_sales(spark.read.table("sales_bronze"))  # noqa: F821
    return cleaned.dropDuplicates().withColumn(
        "_order_versions", F.count("*").over(Window.partitionBy("order_id"))
    )


@dp.materialized_view(name="sales_gold", comment="Daily regional sales aggregates")
def sales_gold():
    return (
        spark.read.table("sales_silver")  # noqa: F821
        .groupBy("order_date", "region")
        .agg(F.count("*").alias("order_count"), F.sum("revenue").alias("revenue"))
    )
