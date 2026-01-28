"""Show sample data from consumption_velocity dimension.

All calculations are per part per location (location-specific).
"""

import sys
from pathlib import Path

# Add project root to path
project_root = Path(__file__).parent.parent
sys.path.insert(0, str(project_root))

import polars as pl

from src.dimensions.consumption_velocity import calculate_consumption_velocity
from src.exploration import load_raw_data


def main():
    """Load data and show consumption_velocity dimension sample."""
    pl.Config.set_tbl_cols(-1)  # Show all columns, no "..." truncation
    print("Loading sales_history data...")
    try:
        sales_df = load_raw_data("sales_history")
        print(f"✓ Loaded {len(sales_df):,} records from sales_history")
    except FileNotFoundError as e:
        print(f"✗ Error: {e}")
        print("\nPlease materialize raw_sales_history first:")
        print("  dagster asset materialize -f src/definitions.py --select raw_sales_history")
        return 1
    
    print("\nCalculating consumption_velocity dimension...")
    result = calculate_consumption_velocity(sales_df)
    print(f"✓ Calculated consumption velocity for {len(result):,} part-location combinations")
    
    print("\n" + "=" * 100)
    print("SAMPLE DATA - consumption_velocity")
    print("=" * 100)
    
    # Show first 10 rows
    print("\nFirst 10 rows:")
    print(result.head(10))
    
    # Show summary statistics
    print("\n" + "=" * 100)
    print("SUMMARY STATISTICS")
    print("=" * 100)
    print(f"\nTotal part-location combinations: {len(result):,}")
    
    # Count by trend
    increasing = result.filter(result["consumption_trend"] == "increasing")
    decreasing = result.filter(result["consumption_trend"] == "decreasing")
    stable = result.filter(result["consumption_trend"] == "stable")
    insufficient = result.filter(result["consumption_trend"] == "insufficient_data")
    
    print(f"\nTrend distribution:")
    print(f"  - Increasing: {len(increasing):,} ({len(increasing)/len(result)*100:.1f}%)")
    print(f"  - Decreasing: {len(decreasing):,} ({len(decreasing)/len(result)*100:.1f}%)")
    print(f"  - Stable: {len(stable):,} ({len(stable)/len(result)*100:.1f}%)")
    print(f"  - Insufficient data: {len(insufficient):,} ({len(insufficient)/len(result)*100:.1f}%)")
    
    if len(result) > 0:
        print(f"\nAverage monthly consumption: {result['avg_monthly_consumption'].mean():.2f} units/month")
        print(f"Median monthly consumption: {result['avg_monthly_consumption'].median():.2f} units/month")
        print(f"Min monthly consumption: {result['avg_monthly_consumption'].min():.2f} units/month")
        print(f"Max monthly consumption: {result['avg_monthly_consumption'].max():.2f} units/month")
    
    # Show top 10 increasing trends
    if len(increasing) > 0:
        print("\n" + "=" * 100)
        print("TOP 10 INCREASING CONSUMPTION TRENDS")
        print("=" * 100)
        top_10_increasing = increasing.sort("avg_monthly_consumption", descending=True).head(10)
        for row in top_10_increasing.iter_rows(named=True):
            recent = row.get("recent_avg_consumption", 0)
            previous = row.get("previous_avg_consumption", 0)
            change_pct = ((recent - previous) / previous * 100) if previous > 0 else 0
            print(
                f"  {row['part_number']:15s} @ {row['location']:5s}: "
                f"{row['avg_monthly_consumption']:8.2f} units/month "
                f"(↑ {change_pct:+.1f}%, {row['num_months']:2d} months)"
            )
    
    # Show top 10 decreasing trends
    if len(decreasing) > 0:
        print("\n" + "=" * 100)
        print("TOP 10 DECREASING CONSUMPTION TRENDS")
        print("=" * 100)
        top_10_decreasing = decreasing.sort("avg_monthly_consumption", descending=True).head(10)
        for row in top_10_decreasing.iter_rows(named=True):
            recent = row.get("recent_avg_consumption", 0)
            previous = row.get("previous_avg_consumption", 0)
            change_pct = ((recent - previous) / previous * 100) if previous > 0 else 0
            print(
                f"  {row['part_number']:15s} @ {row['location']:5s}: "
                f"{row['avg_monthly_consumption']:8.2f} units/month "
                f"(↓ {change_pct:+.1f}%, {row['num_months']:2d} months)"
            )
    
    # Show schema
    print("\n" + "=" * 100)
    print("SCHEMA")
    print("=" * 100)
    print(result.schema)
    
    return 0


if __name__ == "__main__":
    sys.exit(main())
