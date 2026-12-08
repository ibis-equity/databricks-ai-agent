import importlib.util
import os
import sys
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace

import pytest

pyspark = pytest.importorskip("pyspark")

from pyspark.sql import SparkSession  # noqa: E402


@pytest.fixture(scope="module")
def spark():
    os.environ["PYSPARK_PYTHON"] = sys.executable
    session = (
        SparkSession.builder.master("local[1]")
        .appName("agent-pipeline-tests")
        .config("spark.ui.enabled", "false")
        .config("spark.sql.shuffle.partitions", "1")
        .getOrCreate()
    )
    session.sparkContext.setLogLevel("ERROR")
    yield session
    session.stop()


@pytest.fixture
def pipeline(spark, monkeypatch):
    def decorator(**_):
        return lambda function: function

    def expectation(*_):
        return lambda function: function

    monkeypatch.setattr(
        pyspark,
        "pipelines",
        SimpleNamespace(
            table=decorator,
            materialized_view=decorator,
            expect_or_drop=expectation,
            expect_or_fail=expectation,
        ),
        raising=False,
    )
    root = Path(__file__).resolve().parents[1]
    spec = importlib.util.spec_from_file_location("sales_pipeline", root / "pipelines" / "sales.py")
    module = importlib.util.module_from_spec(spec)
    module.spark = spark
    spec.loader.exec_module(module)
    spark.read.schema(module.SOURCE_SCHEMA).json(
        str(root / "data" / "sample_sales.json")
    ).createOrReplaceTempView("sales_bronze")
    return module


def test_sample_quality_and_gold(pipeline):
    raw_silver = pipeline.sales_silver()
    valid = raw_silver.filter(pipeline.VALID_SALE)
    assert valid.count() == 499
    assert pipeline.sales_quarantine().count() == 1
    valid.createOrReplaceTempView("sales_silver")
    result = pipeline.sales_gold().orderBy("order_date", "region").collect()
    assert [(str(row.order_date), row.region, row.order_count, row.revenue) for row in result] == [
        ("2026-11-01", "EAST", 125, Decimal("11200.00")),
        ("2026-11-01", "WEST", 125, Decimal("13360.00")),
        ("2026-11-02", "EAST", 125, Decimal("14185.00")),
        ("2026-11-02", "WEST", 124, Decimal("13775.00")),
    ]


def test_reporting_input_grain_and_kpi_baselines(pipeline):
    from pyspark.sql import functions as F

    silver = pipeline.sales_silver().filter(pipeline.VALID_SALE)
    result = silver.agg(
        F.count("*").alias("orders"),
        F.countDistinct("order_id").alias("unique_orders"),
        F.sum("quantity").alias("units"),
        F.sum("revenue").alias("revenue"),
        F.countDistinct("customer_id").alias("customers"),
    ).first()
    assert result.orders == result.unique_orders == 499
    assert result.units == 1492
    assert result.customers == 50
    assert result.revenue == Decimal("52520.00")
    assert round(result.revenue / result.orders, 2) == Decimal("105.25")


def test_batch_002_meets_expectations_and_has_unique_orders(pipeline, spark):
    root = Path(__file__).resolve().parents[1]
    spark.read.schema(pipeline.SOURCE_SCHEMA).json(
        str(root / "data" / "batch-002.json")
    ).createOrReplaceTempView("sales_bronze")

    silver = pipeline.sales_silver()
    assert silver.count() == 100
    assert silver.filter(pipeline.VALID_SALE).count() == 100
    assert silver.select("order_id").distinct().count() == 100
    assert pipeline.sales_quarantine().count() == 0


def test_exact_duplicates_collapse_and_conflicts_detected(pipeline, spark):
    original = spark.read.table("sales_bronze")
    original.unionByName(original).createOrReplaceTempView("sales_bronze")
    assert pipeline.sales_silver().filter(pipeline.VALID_SALE).count() == 499
    from pyspark.sql import functions as F

    conflicting = original.filter("order_id = 'o-1001'").withColumn("quantity", F.lit(10))
    original.unionByName(conflicting).createOrReplaceTempView("sales_bronze")
    assert pipeline.sales_silver().filter("_order_versions > 1").count() == 2
