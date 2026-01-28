"""Export full reorder_recommendation dimension to a human-readable file.

Uses the same data as the show script (raw data from qoh_history, sales_history,
part_receipts — typically the ~1000 part-number sample). Writes the complete
dimension result to CSV (semicolon delimiter, comma decimal) for German Excel.
Includes total_availability (latest per part-location), consumption_units_per_day,
and last_available_consumption_date per part-location.

Usage:
    source venv/bin/activate
    python scripts/export_reorder_recommendation.py

Output:
    data/reorder_recommendation_full.csv
"""

import sys
from pathlib import Path

# Add project root to path
project_root = Path(__file__).parent.parent
sys.path.insert(0, str(project_root))

import polars as pl

from src.dimensions.consumption import calculate_consumption_per_part_location
from src.dimensions.reorder_recommendation import calculate_reorder_recommendation
from src.dimensions.time_to_stockout import calculate_time_to_stockout
from src.exploration import load_raw_data

DEFAULT_OUTPUT_PATH = Path("data/reorder_recommendation_full.csv")


def main() -> int:
    """Compute full reorder_recommendation dimension and write to CSV."""
    print("Loading qoh_history data...")
    try:
        qoh_df = load_raw_data("qoh_history")
        print(f"✓ Loaded {len(qoh_df):,} records from qoh_history")
    except FileNotFoundError as e:
        print(f"✗ Error: {e}")
        print("\nPlease run the download script first:")
        print("  source venv/bin/activate && python scripts/download_raw_data.py")
        return 1

    print("Loading sales_history data...")
    try:
        sales_df = load_raw_data("sales_history")
        print(f"✓ Loaded {len(sales_df):,} records from sales_history")
    except FileNotFoundError as e:
        print(f"✗ Error: {e}")
        print("\nPlease run the download script first.")
        return 1

    print("Loading part_receipts data...")
    try:
        part_receipts_df = load_raw_data("part_receipts")
        print(f"✓ Loaded {len(part_receipts_df):,} records from part_receipts")
    except FileNotFoundError as e:
        print(f"✗ Error: {e}")
        print("\nPlease run the download script first.")
        return 1

    print("Calculating consumption dimension...")
    consumption_df = calculate_consumption_per_part_location(sales_df)
    print(f"✓ Consumption: {len(consumption_df):,} part-location combinations")

    print("Calculating time_to_stockout dimension...")
    time_to_stockout_df = calculate_time_to_stockout(qoh_df, consumption_df)
    print(f"✓ Time to stockout: {len(time_to_stockout_df):,} part-location combinations")

    print("Calculating reorder_recommendation dimension...")
    result = calculate_reorder_recommendation(time_to_stockout_df, part_receipts_df)
    print(f"✓ Reorder recommendation: {len(result):,} part-location combinations")

    out_path = project_root / DEFAULT_OUTPUT_PATH
    out_path.parent.mkdir(parents=True, exist_ok=True)

    # German Excel-style CSV: semicolon delimiter, comma as decimal separator
    # (replace literal dot only; Polars str.replace uses regex so "." would match any char)
    float_cols = [c for c in result.columns if result.schema[c] in (pl.Float32, pl.Float64)]
    export_df = result.with_columns(
        [pl.col(c).cast(pl.String).str.replace(r"\.", ",") for c in float_cols]
    ) if float_cols else result
    export_df.write_csv(out_path, separator=";")
    size_kb = out_path.stat().st_size / 1024
    print(f"\n✓ Written: {out_path} ({size_kb:.1f} KB)")
    print(f"  Rows: {len(result):,}  Columns: {len(result.columns)}")
    recommended = result.filter(pl.col("recommend_reorder") == True)
    print(f"  Rows with recommend_reorder=True: {len(recommended):,}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
