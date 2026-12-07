import json
from datetime import date
from decimal import Decimal
from pathlib import Path


def test_sample_has_exactly_500_entries_with_one_invalid_example():
    path = Path(__file__).resolve().parents[1] / "data" / "sample_sales.json"
    rows = [json.loads(line, parse_float=Decimal) for line in path.read_text().splitlines()]
    assert len(rows) == 500
    assert len({row["order_id"] for row in rows}) == 500
    assert all(
        set(row) == {"order_id", "order_date", "customer_id", "region", "quantity", "unit_price"}
        for row in rows
    )
    invalid = [row for row in rows if row["order_id"] == "o-invalid"]
    assert len(invalid) == 1
    assert invalid[0]["order_date"] == "invalid" and invalid[0]["quantity"] == -1
    valid = [row for row in rows if row["order_id"] != "o-invalid"]
    for row in valid:
        date.fromisoformat(row["order_date"])
        assert row["quantity"] > 0 and row["unit_price"] >= 0
    assert sum(row["quantity"] for row in valid) == 1492
    assert sum(row["quantity"] * row["unit_price"] for row in valid) == Decimal("52520.00")
