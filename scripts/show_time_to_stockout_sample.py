"""Show sample data from time_to_stockout dimension."""

import sys
from pathlib import Path

# Add project root to path
project_root = Path(__file__).parent.parent
sys.path.insert(0, str(project_root))

from src.dimensions.consumption import calculate_consumption_per_part_location
from src.dimensions.time_to_stockout import calculate_time_to_stockout
from src.exploration import load_raw_data


def main():
    """Load data and show time_to_stockout dimension sample."""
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
    
    print("\nCalculating time_to_stockout dimension...")
    result = calculate_time_to_stockout(qoh_df, consumption_df)
    print(f"✓ Calculated time to stockout for {len(result):,} part-location combinations")
    
    print("\n" + "=" * 100)
    print("SAMPLE DATA - time_to_stockout")
    print("=" * 100)
    
    # Show first 10 rows
    print("\nFirst 10 rows:")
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
    print(f"No consumption data: {len(no_consumption):,}")
    
    # Total inventory
    print(f"\nTotal quantity available: {result['quantity_available'].sum():,}")
    print(f"Total quantity on hand: {result['quantity_on_hand'].sum():,}")
    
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
