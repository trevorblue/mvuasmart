"""Load the dated NOAA/ICPAC seasonal context for demo and downstream display."""
from __future__ import annotations

import argparse
import json
from datetime import date
from pathlib import Path
from typing import Any


DEFAULT_CONTEXT = (
    Path(__file__).resolve().parents[1]
    / "reference"
    / "climate_outlooks"
    / "ond_2026_context.json"
)


def load_seasonal_context(
    as_of: date | str,
    context_path: str | Path = DEFAULT_CONTEXT,
) -> dict[str, Any]:
    """Return source-attributed seasonal statements and whether ICPAC's season is active."""
    as_of_date = date.fromisoformat(as_of) if isinstance(as_of, str) else as_of
    with Path(context_path).open(encoding="utf-8") as context_file:
        context = json.load(context_file)

    icpac = next(
        source for source in context["sources"] if source["organization"] == "ICPAC"
    )
    valid_from = date.fromisoformat(icpac["valid_from"])
    valid_to = date.fromisoformat(icpac["valid_to"])
    context["as_of"] = as_of_date.isoformat()
    context["icpac_status"] = (
        "in_season" if valid_from <= as_of_date <= valid_to else "outside_valid_period"
    )
    return context


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--as-of", required=True, help="Date to assess, YYYY-MM-DD")
    parser.add_argument(
        "--output",
        type=Path,
        help="Optional JSON output path; prints to stdout when omitted.",
    )
    args = parser.parse_args()
    payload = json.dumps(load_seasonal_context(args.as_of), indent=2, ensure_ascii=False)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(payload + "\n", encoding="utf-8")
    else:
        print(payload)


if __name__ == "__main__":
    main()
