"""Show sample data from parts_out_of_stock dimension.

All calculations are per part per location (location-specific).
"""

import sys
from pathlib import Path

# Add project root to path
project_root = Path(__file__).parent.parent
sys.path.insert(0, str(project_root))

import polars as pl

from src.dimensions.parts_out_of_stock import calculate_parts_out_of_stock
from src.exploration import load_raw_data


def main():
    """Load data and show parts_out_of_stock dimension sample."""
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
    
    print("\nCalculating parts_out_of_stock dimension...")
    result = calculate_parts_out_of_stock(qoh_df)
    print(f"✓ Found {len(result):,} part-location combinations out of stock")
    
    print("\n" + "=" * 100)
    print("SAMPLE DATA - parts_out_of_stock")
    print("=" * 100)
    
    if len(result) == 0:
        print("\n✓ No parts are currently out of stock!")
        return 0
    
    # Show first 10 rows
    print("\nFirst 10 rows:")
    print(result.head(10))
    
    # Show summary statistics
    print("\n" + "=" * 100)
    print("SUMMARY STATISTICS")
    print("=" * 100)
    print(f"\nTotal part-location combinations out of stock: {len(result):,}")
    
    # Count by quantity status
    zero_qty = result.filter(result["quantity_available"] == 0)
    negative_qty = result.filter(result["quantity_available"] < 0)
    
    print(f"  - Zero quantity: {len(zero_qty):,}")
    print(f"  - Negative quantity (backorders): {len(negative_qty):,}")
    
    if len(negative_qty) > 0:
        print(f"\nTotal backordered quantity: {negative_qty['quantity_available'].sum():,}")
        print(f"Average backordered quantity: {negative_qty['quantity_available'].mean():.2f}")
    
    # Show top 10 by most negative quantity (worst backorders)
    if len(negative_qty) > 0:
        print("\n" + "=" * 100)
        print("TOP 10 WORST BACKORDERS (MOST NEGATIVE QUANTITY)")
        print("=" * 100)
        top_10_worst = negative_qty.sort("quantity_available").head(10)
        for row in top_10_worst.iter_rows(named=True):
            print(
                f"  {row['part_number']:15s} @ {row['location']:5s}: "
                f"qty: {row['quantity_available']:8d} "
                f"(total avail: {row['total_availability']:8d})"
            )
    
    # Show out of stock items by part (grouped)
    print("\n" + "=" * 100)
    print("OUT OF STOCK BY PART (first 10 parts)")
    print("=" * 100)
    by_part = result.group_by("part_number").agg([
        pl.col("location").count().alias("location_count"),
        pl.col("quantity_available").sum().alias("quantity_available"),
    ]).sort("location_count", descending=True).head(10)
    
    for row in by_part.iter_rows(named=True):
        print(
            f"  {row['part_number']:15s}: "
            f"{row['location_count']:3d} locations out of stock, "
            f"total qty: {row['quantity_available']:8d}"
        )
    
    # Show out of stock items by location (grouped)
    print("\n" + "=" * 100)
    print("OUT OF STOCK BY LOCATION (first 10 locations)")
    print("=" * 100)
    by_location = result.group_by("location").agg([
        pl.col("part_number").count().alias("part_number_count"),
        pl.col("quantity_available").sum().alias("quantity_available"),
    ]).sort("part_number_count", descending=True).head(10)
    
    for row in by_location.iter_rows(named=True):
        print(
            f"  {row['location']:5s}: "
            f"{row['part_number_count']:3d} parts out of stock, "
            f"total qty: {row['quantity_available']:8d}"
        )
    
    # Show schema
    print("\n" + "=" * 100)
    print("SCHEMA")
    print("=" * 100)
    print(result.schema)
    
    return 0


if __name__ == "__main__":
    sys.exit(main())
