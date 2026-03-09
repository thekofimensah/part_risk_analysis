"""Create 3 sample CSVs from reorder_recommendation dimension.

Samples:
  1. 1000 random part-location rows
  2. 1000 most urgent / highest reorder_priority (recommend_reorder=True, sorted by reorder_priority desc)
  3. 1000 with needs_attention=True

Uses the same pipeline as the show script (consumption → time_to_stockout → optional
po_coverage, expected_arrival, backorder_severity → reorder_recommendation).

Usage:
    source venv/bin/activate
    python scripts/create_reorder_recommendation_sample_csvs.py

Output (in data/):
    reorder_recommendation_sample_random_1000.csv
    reorder_recommendation_sample_most_urgent_1000.csv
    reorder_recommendation_sample_needs_attention_1000.csv
"""

import sys
from pathlib import Path

project_root = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(project_root))

import polars as pl

from src.dimensions.backorder_impact_severity import calculate_backorder_impact_severity
from src.dimensions.consumption import calculate_consumption_per_part_location
from src.dimensions.expected_arrival_coverage import calculate_expected_arrival_coverage
from src.dimensions.location_priority import calculate_location_priority
from src.dimensions.parts_out_of_stock import calculate_parts_out_of_stock
from src.dimensions.po_coverage_adequacy import calculate_po_coverage_adequacy
from src.dimensions.reorder_recommendation import calculate_reorder_recommendation
from src.dimensions.time_to_stockout import calculate_time_to_stockout
from src.exploration import load_raw_data

SAMPLE_SIZE = 1000
DATA_DIR = project_root / "data"


def _compute_reorder_recommendation() -> pl.DataFrame:
    """Load raw data and compute full reorder_recommendation dimension."""
    qoh_df = load_raw_data("qoh_history")
    sales_df = load_raw_data("sales_history")
    part_receipts_df = load_raw_data("part_receipts")

    consumption_df = calculate_consumption_per_part_location(sales_df)
    time_to_stockout_df = calculate_time_to_stockout(qoh_df, consumption_df)

    po_coverage_df = None
    expected_arrival_df = None
    backorder_severity_df = None
    try:
        backorders_df = load_raw_data("sales_backorders")
        parts_out_of_stock_df = calculate_parts_out_of_stock(qoh_df)
        location_priority_df = calculate_location_priority(backorders_df, parts_out_of_stock_df)
        backorder_severity_df = calculate_backorder_impact_severity(backorders_df, location_priority_df)
        expected_arrival_df = calculate_expected_arrival_coverage(
            time_to_stockout_df, backorders_df, consumption_df
        )
        po_coverage_df = calculate_po_coverage_adequacy(
            time_to_stockout_df, backorders_df, part_receipts_df, consumption_df
        )
    except FileNotFoundError:
        pass

    return calculate_reorder_recommendation(
        time_to_stockout_df,
        part_receipts_df,
        po_coverage_adequacy_df=po_coverage_df,
        expected_arrival_coverage_df=expected_arrival_df,
        backorder_severity_df=backorder_severity_df,
    )


def main() -> int:
    """Compute reorder_recommendation, create 3 samples, write CSVs."""
    print("Loading data and computing reorder_recommendation dimension...")
    try:
        result = _compute_reorder_recommendation()
    except FileNotFoundError as e:
        print(f"Error: {e}")
        print("Run download first: source venv/bin/activate && python scripts/download_raw_data.py")
        return 1

    n = len(result)
    print(f"Total part-location rows: {n:,}")

    DATA_DIR.mkdir(parents=True, exist_ok=True)

    # 1. Random sample (up to 1000)
    random_df = result.sample(n=min(SAMPLE_SIZE, n), seed=42)
    path_random = DATA_DIR / "reorder_recommendation_sample_random_1000.csv"
    random_df.write_csv(path_random)
    print(f"  {path_random.name}: {len(random_df):,} rows")

    # 2. Most urgent: recommend_reorder=True, sort by reorder_priority (or urgency_score), take 1000
    recommended = result.filter(pl.col("recommend_reorder") == True)
    if recommended.is_empty():
        sort_col = "urgency_score"
        recommended = result  # fallback: use full result sorted by urgency
    else:
        sort_col = (
            "reorder_priority"
            if "reorder_priority" in recommended.columns
            and recommended["reorder_priority"].null_count() < len(recommended)
            else "urgency_score"
        )
    most_urgent_df = recommended.sort(sort_col, descending=True).head(SAMPLE_SIZE)
    path_urgent = DATA_DIR / "reorder_recommendation_sample_most_urgent_1000.csv"
    most_urgent_df.write_csv(path_urgent)
    print(f"  {path_urgent.name}: {len(most_urgent_df):,} rows (by {sort_col})")

    # 3. Needs attention (up to 1000)
    # needs_attention = True only when "covered" (PO or expected arrival) AND "marginal" (coverage
    # ratio in [0.95, 1.05]). So 0 rows is normal if no part-locations have ratio in that band.
    if "needs_attention" not in result.columns:
        needs_attention_df = pl.DataFrame(schema=result.schema)
        print("  needs_attention column not present (sales_backorders not loaded); writing empty CSV")
    else:
        needs_attention_df = result.filter(pl.col("needs_attention") == True)
        needs_attention_df = needs_attention_df.head(SAMPLE_SIZE)
        if len(needs_attention_df) == 0:
            print("  (0 needs_attention rows is normal if no part-location has coverage ratio in [0.95, 1.05])")
    path_attention = DATA_DIR / "reorder_recommendation_sample_needs_attention_1000.csv"
    needs_attention_df.write_csv(path_attention)
    print(f"  {path_attention.name}: {len(needs_attention_df):,} rows")

    print(f"\nWrote 3 CSVs under {DATA_DIR}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
