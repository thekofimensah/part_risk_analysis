"""Show sample data from time_to_stockout dimension.

All calculations are per part per location (location-specific).
"""

import sys
from pathlib import Path

# Add project root to path
project_root = Path(__file__).parent.parent
sys.path.insert(0, str(project_root))

import polars as pl

from src.dimensions.consumption import calculate_consumption_per_part_location
from src.dimensions.time_to_stockout import calculate_time_to_stockout
from src.exploration import load_raw_data


def main():
    """Load data and show time_to_stockout dimension sample."""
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
    
    print("\nCalculating consumption dimension...")
    consumption_df = calculate_consumption_per_part_location(sales_df)
    print(f"✓ Calculated consumption for {len(consumption_df):,} part-location combinations")
    
    # Show consumption data quality summary if available
    if "has_sufficient_data" in consumption_df.columns:
        sufficient_consumption = consumption_df.filter(pl.col("has_sufficient_data") == True).height
        print(f"  - {sufficient_consumption:,} part-locations with sufficient consumption data (≥3 months)")
    
    print("\nCalculating time_to_stockout dimension...")
    result = calculate_time_to_stockout(qoh_df, consumption_df)
    print(f"✓ Calculated time to stockout for {len(result):,} part-location combinations")
    
    print("\n" + "=" * 100)
    print("SAMPLE DATA - time_to_stockout")
    print("=" * 100)
    
    # Show first 10 rows with sufficient data (if available)
    print("\nFirst 10 rows (with sufficient consumption data):")
    sufficient_data = result.filter(
        (pl.col("has_sufficient_consumption_data") == True) &
        (pl.col("days_to_stockout").is_not_null()) &
        (pl.col("days_to_stockout") > 0)
    )
    if len(sufficient_data) > 0:
        print(sufficient_data.head(10))
    else:
        # Fallback to any rows with consumption data
        with_consumption = result.filter(pl.col("has_consumption_data") == True)
        if len(with_consumption) > 0:
            print(with_consumption.head(10))
        else:
            print(result.head(10))
    
    # Show summary statistics
    print("\n" + "=" * 100)
    print("SUMMARY STATISTICS")
    print("=" * 100)
    print(f"\nTotal part-location combinations: {len(result):,}")
    
    # Filter valid stockout calculations (not null, not out of stock)
    valid_stockout = result.filter(
        (result["days_to_stockout"].is_not_null()) & (result["days_to_stockout"] > 0)
    )
    print(f"Valid stockout calculations: {len(valid_stockout):,}")
    
    if len(valid_stockout) > 0:
        print(f"Mean days to stockout: {valid_stockout['days_to_stockout'].mean():.2f} days")
        print(f"Median days to stockout: {valid_stockout['days_to_stockout'].median():.2f} days")
        print(f"Min days to stockout: {valid_stockout['days_to_stockout'].min():.2f} days")
        print(f"Max days to stockout: {valid_stockout['days_to_stockout'].max():.2f} days")
    
    # Out of stock count
    out_of_stock = result.filter(result["is_out_of_stock"])
    print(f"\nOut of stock (quantity <= 0): {len(out_of_stock):,}")
    
    # No consumption data count
    no_consumption = result.filter(~result["has_consumption_data"])
    print(f"No consumption data: {len(no_consumption):,} ({len(no_consumption)/len(result)*100:.1f}%)")
    
    # Total inventory
    print(f"\nTotal quantity available: {result['quantity_available'].sum():,}")
    print(f"Total availability: {result['total_availability'].sum():,}")
    
    # Show consumption data quality info if available from consumption dimension
    if "has_sufficient_data" in consumption_df.columns:
        # Join to get consumption quality info for items with consumption data
        consumption_quality = consumption_df.select([
            "part_number",
            "location",
            "data_quality_score",
            "confidence_level",
            "has_sufficient_data",
        ])
        
        result_with_quality = result.join(
            consumption_quality,
            on=["part_number", "location"],
            how="left",
        )
        
        # Show quality stats for items with consumption data
        with_consumption = result_with_quality.filter(pl.col("has_consumption_data") == True)
        if len(with_consumption) > 0 and "data_quality_score" in with_consumption.columns:
            # Filter for non-null quality scores
            quality_scores_df = with_consumption.filter(
                pl.col("data_quality_score").is_not_null()
            )
            if len(quality_scores_df) > 0:
                quality_scores = quality_scores_df["data_quality_score"]
                print(f"\nConsumption Data Quality (for items with consumption data):")
                print(f"  Mean quality score: {quality_scores.mean():.2f}/100")
                print(f"  Median quality score: {quality_scores.median():.2f}/100")
                
                if "confidence_level" in with_consumption.columns:
                    confidence_dist = with_consumption["confidence_level"].value_counts()
                    print(f"\n  Confidence level distribution:")
                    for row in confidence_dist.iter_rows(named=True):
                        pct = row["count"] / len(with_consumption) * 100
                        print(f"    {row['confidence_level']:15s}: {row['count']:6,} ({pct:5.1f}%)")
    
    # Show top 10 by days to stockout (most urgent - lowest days)
    if len(valid_stockout) > 0:
        print("\n" + "=" * 100)
        print("TOP 10 MOST URGENT (LOWEST DAYS TO STOCKOUT)")
        print("=" * 100)
        top_10_urgent = valid_stockout.sort("days_to_stockout").head(10)
        for row in top_10_urgent.iter_rows(named=True):
            print(
                f"  {row['part_number']:15s} @ {row['location']:5s}: "
                f"{row['days_to_stockout']:7.2f} days remaining "
                f"(qty: {row['quantity_available']:6d}, "
                f"consumption: {row['avg_daily_consumption']:6.2f}/day)"
            )
    
    # Show top 10 by days to stockout (safest - highest days)
    if len(valid_stockout) > 0:
        print("\n" + "=" * 100)
        print("TOP 10 SAFEST (HIGHEST DAYS TO STOCKOUT)")
        print("=" * 100)
        top_10_safe = valid_stockout.sort("days_to_stockout", descending=True).head(10)
        for row in top_10_safe.iter_rows(named=True):
            print(
                f"  {row['part_number']:15s} @ {row['location']:5s}: "
                f"{row['days_to_stockout']:7.2f} days remaining "
                f"(qty: {row['quantity_available']:6d}, "
                f"consumption: {row['avg_daily_consumption']:6.2f}/day)"
            )
    
    # Show out of stock items
    if len(out_of_stock) > 0:
        print("\n" + "=" * 100)
        print("OUT OF STOCK ITEMS (first 10)")
        print("=" * 100)
        for row in out_of_stock.head(10).iter_rows(named=True):
            consumption_info = (
                f"consumption: {row['avg_daily_consumption']:.2f}/day"
                if row["has_consumption_data"]
                else "no consumption data"
            )
            print(
                f"  {row['part_number']:15s} @ {row['location']:5s}: "
                f"qty: {row['quantity_available']:6d} ({consumption_info})"
            )
    
    # Show schema
    print("\n" + "=" * 100)
    print("SCHEMA")
    print("=" * 100)
    print(result.schema)
    
    return 0


if __name__ == "__main__":
    sys.exit(main())
