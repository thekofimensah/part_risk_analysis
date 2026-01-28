"""Show sample data from consumption_per_part_location dimension.

All calculations are per part per location (location-specific).
"""

import sys
from pathlib import Path

# Add project root to path
project_root = Path(__file__).parent.parent
sys.path.insert(0, str(project_root))

import polars as pl

from src.dimensions.consumption import calculate_consumption_per_part_location
from src.exploration import load_raw_data


def main():
    """Load sales_history data and show consumption dimension sample."""
    pl.Config.set_tbl_cols(-1)  # Show all columns, no "..." truncation
    print("Loading sales_history data...")
    try:
        df = load_raw_data("sales_history")
        print(f"✓ Loaded {len(df):,} records from sales_history")
    except FileNotFoundError as e:
        print(f"✗ Error: {e}")
        print("\nPlease materialize raw_sales_history first:")
        print("  dagster asset materialize -f src/definitions.py --select raw_sales_history")
        return 1
    
    print("\nCalculating consumption dimension...")
    result = calculate_consumption_per_part_location(df)
    
    print(f"✓ Calculated consumption for {len(result):,} part-location combinations")
    print("\n" + "=" * 100)
    print("SAMPLE DATA - consumption_per_part_location")
    print("=" * 100)
    
    # Show first 10 rows
    print("\nFirst 10 rows:")
    print(result.head(10))
    
    # Show summary statistics
    print("\n" + "=" * 100)
    print("SUMMARY STATISTICS")
    print("=" * 100)
    print(f"\nTotal part-location combinations: {len(result):,}")
    print(f"Mean daily consumption: {result['avg_daily_consumption'].mean():.4f} units/day")
    print(f"Median daily consumption: {result['avg_daily_consumption'].median():.4f} units/day")
    print(f"Min daily consumption: {result['avg_daily_consumption'].min():.4f} units/day")
    print(f"Max daily consumption: {result['avg_daily_consumption'].max():.4f} units/day")
    print(f"Total quantity across all parts: {result['total_quantity'].sum():,}")
    
    # Show sophisticated enhancements if available
    if "data_quality_score" in result.columns:
        print("\n" + "=" * 100)
        print("DATA QUALITY & CONFIDENCE STATISTICS")
        print("=" * 100)
        quality_stats = result["data_quality_score"].describe()
        # describe() returns a DataFrame, extract values
        stats_dict = quality_stats.to_dicts()[0] if len(quality_stats) > 0 else {}
        print(f"\nData Quality Score:")
        print(f"  Mean: {result['data_quality_score'].mean():.2f}")
        print(f"  Median: {result['data_quality_score'].median():.2f}")
        print(f"  Min: {result['data_quality_score'].min():.2f}")
        print(f"  Max: {result['data_quality_score'].max():.2f}")
        
        if "confidence_level" in result.columns:
            confidence_counts = result["confidence_level"].value_counts().sort("count", descending=True)
            print(f"\nConfidence Level Distribution:")
            for row in confidence_counts.iter_rows(named=True):
                pct = row["count"] / len(result) * 100
                print(f"  {row['confidence_level']:15s}: {row['count']:6,} ({pct:5.1f}%)")
        
        if "has_sufficient_data" in result.columns:
            sufficient_count = result.filter(pl.col("has_sufficient_data") == True).height
            print(f"\nPart-locations with sufficient data (≥3 months): {sufficient_count:,} / {len(result):,} ({sufficient_count/len(result)*100:.1f}%)")
        
        if "avg_daily_consumption_lower_95ci" in result.columns and "avg_daily_consumption_upper_95ci" in result.columns:
            # Calculate average CI width as percentage of mean
            result_with_ci = result.filter(
                pl.col("avg_daily_consumption_lower_95ci").is_not_null() &
                pl.col("avg_daily_consumption_upper_95ci").is_not_null() &
                (pl.col("avg_daily_consumption") > 0)
            )
            if len(result_with_ci) > 0:
                ci_widths = (
                    (result_with_ci["avg_daily_consumption_upper_95ci"] - 
                     result_with_ci["avg_daily_consumption_lower_95ci"]) / 
                    result_with_ci["avg_daily_consumption"] * 100
                )
                print(f"\nConfidence Interval Statistics:")
                print(f"  Average CI width: {ci_widths.mean():.1f}% of mean consumption")
                print(f"  Median CI width: {ci_widths.median():.1f}% of mean consumption")
                print(f"  (Wider intervals indicate higher uncertainty)")
    
    # Show top 10 by consumption
    print("\n" + "=" * 100)
    print("TOP 10 BY DAILY CONSUMPTION")
    print("=" * 100)
    top_10 = result.sort("avg_daily_consumption", descending=True).head(10)
    for row in top_10.iter_rows(named=True):
        print(
            f"  {row['part_number']:15s} @ {row['location']:5s}: "
            f"{row['avg_daily_consumption']:8.4f} units/day "
            f"({row['total_quantity']:6d} total, {row['num_months']:2d} months, "
            f"{row['first_date']} to {row['last_date']})"
        )
    
    # Show schema
    print("\n" + "=" * 100)
    print("SCHEMA")
    print("=" * 100)
    print(result.schema)
    
    return 0


if __name__ == "__main__":
    sys.exit(main())
