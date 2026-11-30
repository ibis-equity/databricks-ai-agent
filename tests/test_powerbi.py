import json
from pathlib import Path

from scripts.build_powerbi_model import build_script

ROOT = Path(__file__).resolve().parents[1]


def test_desktop_script_matches_canonical_model():
    assert (ROOT / "powerbi" / "sales-model.tmdl").read_text(encoding="utf-8") == build_script(ROOT)


def test_import_model_uses_order_grain_and_explicit_measures():
    sales = (ROOT / "powerbi" / "model" / "tables" / "Sales.tmdl").read_text()
    assert "mode: import" in sales
    assert '[Name] = "sales_silver"' in sales
    assert 'List.Contains({"Table", "View"}, [Kind])' in sales
    assert "measure Orders = COUNTROWS(Sales)" in sales
    assert "measure 'Average Order Value' = DIVIDE([Revenue], [Orders])" in sales
    assert "measure Units = SUM(Sales[Quantity])" in sales
    assert "Currency.Type" in sales
    assert "NOT ISBLANK(CurrentRevenue) && NOT ISBLANK(PreviousRevenue)" in sales
    assert "ALLSELECTED('Region'[Region])" in sales
    assert "ISINSCOPE('Region'[Region])" in sales
    assert sales.count("\tmeasure ") == 19


def test_relationships_and_calendar_sorting():
    model = ROOT / "powerbi" / "model"
    relationships = (model / "relationships.tmdl").read_text()
    calendar = (model / "tables" / "Calendar.tmdl").read_text()
    assert relationships.count("crossFilteringBehavior: oneDirection") == 2
    assert "toColumn: Calendar.Date" in relationships
    assert "toColumn: Region.Region" in relationships
    assert "CALENDAR(DATE(FirstYear, 1, 1), DATE(LastYear, 12, 31))" in calendar
    assert "sortByColumn: 'Year Month Sort'" in calendar
    assert "sortByColumn: 'Month Number'" in calendar
    assert "\t\tisKey" in calendar


def test_theme_is_valid_json_with_colors():
    theme = json.loads((ROOT / "powerbi" / "theme.json").read_text())
    assert theme["name"] == "Databricks Sales"
    assert len(theme["dataColors"]) == 6
    for color in theme["dataColors"]:
        assert len(color) == 7 and color.startswith("#")
        int(color[1:], 16)
