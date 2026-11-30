"""Combine the source model into a Power BI Desktop TMDL-view script."""

import argparse
from pathlib import Path


def build_script(root: Path) -> str:
    model = root / "powerbi" / "model"
    paths = [
        model / "expressions.tmdl",
        model / "tables" / "Sales.tmdl",
        model / "tables" / "Calendar.tmdl",
        model / "tables" / "Region.tmdl",
        model / "relationships.tmdl",
    ]
    sections = [path.read_text(encoding="utf-8").rstrip() for path in paths]
    body = "\n\n".join(sections)
    return (
        "createOrReplace\n"
        + "\n".join(f"\t{line}" if line else "" for line in body.splitlines())
        + "\n"
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--check", action="store_true", help="Fail if the generated script is stale"
    )
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    destination = root / "powerbi" / "sales-model.tmdl"
    script = build_script(root)
    if args.check:
        if not destination.exists() or destination.read_text(encoding="utf-8") != script:
            raise SystemExit("Power BI script is stale; run scripts\\build_powerbi_model.py")
        print("Power BI TMDL script is up to date")
    else:
        destination.write_text(script, encoding="utf-8")
        print(f"Generated {destination}")


if __name__ == "__main__":
    main()
