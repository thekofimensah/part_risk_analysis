"""Show sample data from location_priority dimension.

All calculations are per part per location (location-specific).
"""

import sys
from pathlib import Path

# Add project root to path
project_root = Path(__file__).parent.parent
sys.path.insert(0, str(project_root))

import polars as pl

from src.dimensions.location_priority import calculate_location_priority
from src.dimensions.parts_out_of_stock import calculate_parts_out_of_stock
from src.exploration import load_raw_data


def main():
    """Load data and show location_priority dimension sample."""
    pl.Config.set_tbl_cols(-1)  # Show all columns, no "..." truncation
    print("Loading sales_backorders data...")
    try:
        backorders_df = load_raw_data("sales_backorders")
        print(f"✓ Loaded {len(backorders_df):,} records from sales_backorders")
    except FileNotFoundError as e:
        print(f"✗ Error: {e}")
        print("\nPlease materialize raw_sales_backorders first:")
        print("  dagster asset materialize -f src/definitions.py --select raw_sales_backorders")
        return 1
    
    print("\nLoading qoh_history data...")
    try:
        qoh_df = load_raw_data("qoh_history")
        print(f"✓ Loaded {len(qoh_df):,} records from qoh_history")
    except FileNotFoundError as e:
        print(f"✗ Error: {e}")
        print("\nPlease materialize raw_qoh_history first:")
        print("  dagster asset materialize -f src/definitions.py --select raw_qoh_history")
        return 1
    
    print("\nCalculating parts_out_of_stock dimension...")
    parts_out_of_stock_df = calculate_parts_out_of_stock(qoh_df)
    print(f"✓ Found {len(parts_out_of_stock_df):,} parts out of stock")
    
    print("\nCalculating location_priority dimension...")
    result = calculate_location_priority(backorders_df, parts_out_of_stock_df)
    print(f"✓ Calculated priority for {len(result):,} part-location combinations")
    
    print("\n" + "=" * 100)
    print("SAMPLE DATA - location_priority")
    print("=" * 100)
    
    # Show first 10 rows
    print("\nFirst 10 rows:")
    print(result.head(10))
    
    # Show summary statistics
    print("\n" + "=" * 100)
    print("SUMMARY STATISTICS")
    print("=" * 100)
    print(f"\nTotal part-location combinations: {len(result):,}")
    
    if len(result) > 0:
        print(f"\nPriority score statistics:")
        print(f"  Mean: {result['priority_score'].mean():.2f}")
        print(f"  Median: {result['priority_score'].median():.2f}")
        print(f"  Min: {result['priority_score'].min():.2f}")
        print(f"  Max: {result['priority_score'].max():.2f}")
        
        print(f"\nBackorder dollar value statistics:")
        print(f"  Total: ${result['backorder_dollar_value'].sum():,.2f}")
        print(f"  Mean: ${result['backorder_dollar_value'].mean():,.2f}")
        print(f"  Median: ${result['backorder_dollar_value'].median():,.2f}")
        print(f"  Max: ${result['backorder_dollar_value'].max():,.2f}")
    
    # Count out of stock
    out_of_stock = result.filter(result["is_out_of_stock"])
    print(f"\nOut of stock items: {len(out_of_stock):,} ({len(out_of_stock)/len(result)*100:.1f}%)")
    
    # Show top 10 highest priority
    print("\n" + "=" * 100)
    print("TOP 10 HIGHEST PRIORITY")
    print("=" * 100)
    top_10_priority = result.sort("priority_score", descending=True).head(10)
    for row in top_10_priority.iter_rows(named=True):
        oos_marker = " [OUT OF STOCK]" if row["is_out_of_stock"] else ""
        print(
            f"  {row['part_number']:15s} @ {row['location']:5s}: "
            f"priority: {row['priority_score']:6.2f}, "
            f"$ {row['backorder_dollar_value']:10,.2f}, "
            f"qty: {row['quantity_backordered']:6d}{oos_marker}"
        )
    
    # Show top 10 by dollar value
    print("\n" + "=" * 100)
    print("TOP 10 BY BACKORDER DOLLAR VALUE")
    print("=" * 100)
    top_10_dollar = result.sort("backorder_dollar_value", descending=True).head(10)
    for row in top_10_dollar.iter_rows(named=True):
        oos_marker = " [OUT OF STOCK]" if row["is_out_of_stock"] else ""
        print(
            f"  {row['part_number']:15s} @ {row['location']:5s}: "
            f"$ {row['backorder_dollar_value']:12,.2f}, "
            f"priority: {row['priority_score']:6.2f}, "
            f"qty: {row['quantity_backordered']:6d}{oos_marker}"
        )
    
    # Show schema
    print("\n" + "=" * 100)
    print("SCHEMA")
    print("=" * 100)
    print(result.schema)
    
    return 0


if __name__ == "__main__":
    sys.exit(main())
