"""Show sample data from po_coverage_adequacy dimension.

All calculations are per part per location (location-specific).
Location information is preserved from time_to_stockout dimension even when
part_receipts data doesn't have Location column.
"""

import sys
from pathlib import Path

# Add project root to path
project_root = Path(__file__).parent.parent
sys.path.insert(0, str(project_root))

import math

import polars as pl

from src.dimensions.consumption import calculate_consumption_per_part_location
from src.dimensions.po_coverage_adequacy import calculate_po_coverage_adequacy
from src.dimensions.time_to_stockout import calculate_time_to_stockout
from src.exploration import load_raw_data


def main():
    """Load data and show po_coverage_adequacy dimension sample."""
    pl.Config.set_tbl_cols(-1)  # Show all columns, no "..." truncation
    print("Loading qoh_history data...")
    try:
        qoh_df = load_raw_data("qoh_history")
        print(f"✓ Loaded {len(qoh_df):,} records from qoh_history")
    except FileNotFoundError as e:
        print(f"✗ Error: {e}")
        print("\nPlease materialize raw_qoh_history first:")
        print("  dagster asset materialize -f src/definitions.py --select raw_qoh_history")
        return 1
    
    print("\nLoading sales_history data...")
    try:
        sales_df = load_raw_data("sales_history")
        print(f"✓ Loaded {len(sales_df):,} records from sales_history")
    except FileNotFoundError as e:
        print(f"✗ Error: {e}")
        print("\nPlease materialize raw_sales_history first:")
        print("  dagster asset materialize -f src/definitions.py --select raw_sales_history")
        return 1
    
    print("\nLoading sales_backorders data...")
    try:
        backorders_df = load_raw_data("sales_backorders")
        print(f"✓ Loaded {len(backorders_df):,} records from sales_backorders")
    except FileNotFoundError as e:
        print(f"✗ Error: {e}")
        print("\nPlease materialize raw_sales_backorders first:")
        print("  dagster asset materialize -f src/definitions.py --select raw_sales_backorders")
        return 1
    
    print("\nLoading part_receipts data...")
    try:
        part_receipts_df = load_raw_data("part_receipts")
        print(f"✓ Loaded {len(part_receipts_df):,} records from part_receipts")
    except FileNotFoundError as e:
        print(f"✗ Error: {e}")
        print("\nPlease materialize raw_part_receipts first:")
        print("  dagster asset materialize -f src/definitions.py --select raw_part_receipts")
        return 1
    
    print("\nCalculating consumption dimension...")
    consumption_df = calculate_consumption_per_part_location(sales_df)
    print(f"✓ Calculated consumption for {len(consumption_df):,} part-location combinations")
    
    # Show consumption data quality summary if available
    if "has_sufficient_data" in consumption_df.columns:
        sufficient_consumption = consumption_df.filter(pl.col("has_sufficient_data") == True).height
        print(f"  - {sufficient_consumption:,} part-locations with sufficient consumption data (≥3 months)")
    
    print("\nCalculating time_to_stockout dimension...")
    time_to_stockout_df = calculate_time_to_stockout(qoh_df, consumption_df)
    print(f"✓ Calculated time to stockout for {len(time_to_stockout_df):,} part-location combinations")
    
    supplier_reliability_df = None
    try:
        from src.dimensions.supplier_reliability_per_location import (
            calculate_supplier_reliability_per_location,
        )
        supplier_reliability_df = calculate_supplier_reliability_per_location(part_receipts_df)
        print(f"✓ Computed supplier_reliability for {len(supplier_reliability_df):,} rows (optional uncertainty widening)")
    except Exception:
        pass

    print("\nCalculating po_coverage_adequacy dimension...")
    result = calculate_po_coverage_adequacy(
        time_to_stockout_df,
        backorders_df,
        part_receipts_df,
        consumption_df,
        supplier_reliability_df=supplier_reliability_df,
    )
    print(f"✓ Calculated PO coverage adequacy for {len(result):,} part-location combinations")
    
    print("\n" + "=" * 100)
    print("SAMPLE DATA - po_coverage_adequacy")
    print("=" * 100)
    
    # Show first 10 rows with meaningful data (adequate or inadequate coverage, not inf)
    print("\nFirst 10 rows (with meaningful coverage data):")
    meaningful = result.filter(
        (pl.col("coverage_ratio").is_finite()) &
        (pl.col("has_sufficient_consumption_data") == True)
    )
    if len(meaningful) > 0:
        print(meaningful.head(10))
    else:
        # Fallback to any rows with finite coverage ratio
        finite_ratio = result.filter(pl.col("coverage_ratio").is_finite())
        if len(finite_ratio) > 0:
            print(finite_ratio.head(10))
        else:
            print(result.head(10))
    
    # Show summary statistics
    print("\n" + "=" * 100)
    print("SUMMARY STATISTICS")
    print("=" * 100)
    print(f"\nTotal part-location combinations: {len(result):,}")
    
    # Count coverage status
    adequate = result.filter(result["coverage_adequate"])
    inadequate = result.filter(~result["coverage_adequate"])
    
    print(f"\nPO Coverage status:")
    print(f"  Adequate: {len(adequate):,} ({len(adequate)/len(result)*100:.1f}%)")
    print(f"  Inadequate: {len(inadequate):,} ({len(inadequate)/len(result)*100:.1f}%)")
    if "coverage_marginal" in result.columns:
        marginal = result.filter(result["coverage_marginal"])
        if len(marginal) > 0:
            print(f"  Coverage marginal (ratio in [0.95, 1.05]): {len(marginal):,}")
    
    if len(result) > 0:
        print(f"\nCoverage ratio statistics:")
        valid_ratio = result.filter(result["coverage_ratio"].is_finite())
        if len(valid_ratio) > 0:
            print(f"  Mean: {valid_ratio['coverage_ratio'].mean():.3f}")
            print(f"  Median: {valid_ratio['coverage_ratio'].median():.3f}")
            print(f"  Min: {valid_ratio['coverage_ratio'].min():.3f}")
            print(f"  Max: {valid_ratio['coverage_ratio'].max():.3f}")
        
        print(f"\nOutstanding PO quantity statistics:")
        print(f"  Total: {result['outstanding_po_quantity'].sum():,}")
        print(f"  Mean: {result['outstanding_po_quantity'].mean():.2f}")
        print(f"  Max: {result['outstanding_po_quantity'].max():,}")
        
        print(f"\nDays until arrival statistics:")
        valid_days = result.filter(result["days_until_arrival"].is_not_null() & (result["days_until_arrival"] > 0))
        if len(valid_days) > 0:
            print(f"  Mean: {valid_days['days_until_arrival'].mean():.2f} days")
            print(f"  Median: {valid_days['days_until_arrival'].median():.2f} days")
            print(f"  Min: {valid_days['days_until_arrival'].min():.2f} days")
            print(f"  Max: {valid_days['days_until_arrival'].max():.2f} days")
    
    # Show top 10 inadequate coverage (most critical)
    if len(inadequate) > 0:
        print("\n" + "=" * 100)
        print("TOP 10 INADEQUATE COVERAGE (MOST CRITICAL)")
        print("=" * 100)
        # Sort by coverage ratio (lowest first) and days until arrival
        critical = inadequate.filter(inadequate["coverage_ratio"].is_finite()).sort("coverage_ratio").head(10)
        if len(critical) == 0:
            critical = inadequate.head(10)
        
        for row in critical.iter_rows(named=True):
            ratio_val = row.get("coverage_ratio")
            if ratio_val is None or not math.isfinite(ratio_val):
                ratio_str = "inf"
            else:
                ratio_str = f"{ratio_val:6.3f}"
            print(
                f"  {row['part_number']:15s} @ {row['location']:5s}: "
                f"coverage ratio: {ratio_str:>8s}, "
                f"outstanding PO: {row['outstanding_po_quantity']:6d}, "
                f"arrival in: {row.get('days_until_arrival', 0) or 0:4d} days, "
                f"consumption until arrival: {row.get('consumption_until_arrival', 0) or 0:8.2f}"
            )
    
    # Show top 10 adequate coverage
    if len(adequate) > 0:
        print("\n" + "=" * 100)
        print("TOP 10 ADEQUATE COVERAGE (BEST RATIOS)")
        print("=" * 100)
        top_10_adequate = adequate.filter(adequate["coverage_ratio"].is_finite()).sort("coverage_ratio", descending=True).head(10)
        if len(top_10_adequate) == 0:
            top_10_adequate = adequate.head(10)
        
        for row in top_10_adequate.iter_rows(named=True):
            ratio_val = row.get("coverage_ratio")
            if ratio_val is None or not math.isfinite(ratio_val):
                ratio_str = "inf"
            else:
                ratio_str = f"{ratio_val:6.3f}"
            print(
                f"  {row['part_number']:15s} @ {row['location']:5s}: "
                f"coverage ratio: {ratio_str:>8s}, "
                f"outstanding PO: {row['outstanding_po_quantity']:6d}, "
                f"arrival in: {row.get('days_until_arrival', 0) or 0:4d} days"
            )
    
    # Show schema
    print("\n" + "=" * 100)
    print("SCHEMA")
    print("=" * 100)
    print(result.schema)
    
    return 0


if __name__ == "__main__":
    sys.exit(main())
