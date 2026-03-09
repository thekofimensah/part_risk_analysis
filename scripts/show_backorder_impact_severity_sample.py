"""Show sample data from backorder_impact_severity dimension.

All calculations are per part per location (location-specific).
Severity is weighted by location_priority when available (same dollar amount
matters more at higher-priority locations).
"""

import sys
from pathlib import Path

# Add project root to path
project_root = Path(__file__).parent.parent
sys.path.insert(0, str(project_root))

import polars as pl

from src.dimensions.backorder_impact_severity import calculate_backorder_impact_severity
from src.dimensions.location_priority import calculate_location_priority
from src.dimensions.parts_out_of_stock import calculate_parts_out_of_stock
from src.exploration import load_raw_data


def main():
    """Load data and show backorder_impact_severity dimension sample."""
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

    location_priority_df = None
    try:
        qoh_df = load_raw_data("qoh_history")
        parts_out_of_stock_df = calculate_parts_out_of_stock(qoh_df)
        location_priority_df = calculate_location_priority(backorders_df, parts_out_of_stock_df)
        print(f"✓ Computed location_priority for severity weighting ({len(location_priority_df):,} rows)")
    except FileNotFoundError:
        print("⚠ qoh_history not found; severity computed without location_priority weighting")

    print("\nCalculating backorder_impact_severity dimension...")
    result = calculate_backorder_impact_severity(backorders_df, location_priority_df)
    print(f"✓ Calculated severity for {len(result):,} part-location combinations")
    
    print("\n" + "=" * 100)
    print("SAMPLE DATA - backorder_impact_severity")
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
        print(f"\nSeverity score statistics:")
        print(f"  Mean: {result['severity_score'].mean():.2f}")
        print(f"  Median: {result['severity_score'].median():.2f}")
        print(f"  Min: {result['severity_score'].min():.2f}")
        print(f"  Max: {result['severity_score'].max():.2f}")
        
        print(f"\nBackorder dollar value statistics:")
        print(f"  Total: ${result['backorder_dollar_value'].sum():,.2f}")
        print(f"  Mean: ${result['backorder_dollar_value'].mean():,.2f}")
        print(f"  Median: ${result['backorder_dollar_value'].median():,.2f}")
        print(f"  Max: ${result['backorder_dollar_value'].max():,.2f}")
        
        print(f"\nFill rate statistics:")
        print(f"  Mean: {result['fill_rate'].mean():.3f}")
        print(f"  Median: {result['fill_rate'].median():.3f}")
        print(f"  Min: {result['fill_rate'].min():.3f}")
        print(f"  Max: {result['fill_rate'].max():.3f}")
    
    # Count by customer type
    by_customer = result.group_by("customer_type").agg([
        pl.col("part_number").count().alias("part_number_count"),
        pl.col("backorder_dollar_value").sum().alias("backorder_dollar_value_sum"),
        pl.col("severity_score").mean().alias("severity_score"),
    ]).sort("backorder_dollar_value_sum", descending=True)
    
    print("\n" + "=" * 100)
    print("SEVERITY BY CUSTOMER TYPE")
    print("=" * 100)
    for row in by_customer.iter_rows(named=True):
        print(
            f"  {row['customer_type']:15s}: "
            f"{row['part_number_count']:5d} parts, "
            f"$ {row['backorder_dollar_value_sum']:12,.2f} total, "
            f"avg severity: {row['severity_score']:6.2f}"
        )
    
    # Show top 10 highest severity
    print("\n" + "=" * 100)
    print("TOP 10 HIGHEST SEVERITY")
    print("=" * 100)
    top_10_severity = result.sort("severity_score", descending=True).head(10)
    for row in top_10_severity.iter_rows(named=True):
        print(
            f"  {row['part_number']:15s} @ {row['location']:5s}: "
            f"severity: {row['severity_score']:6.2f}, "
            f"$ {row['backorder_dollar_value']:10,.2f}, "
            f"fill rate: {row['fill_rate']:.3f}, "
            f"customer: {row['customer_type']}"
        )
    
    # Show top 10 by dollar value
    print("\n" + "=" * 100)
    print("TOP 10 BY BACKORDER DOLLAR VALUE")
    print("=" * 100)
    top_10_dollar = result.sort("backorder_dollar_value", descending=True).head(10)
    for row in top_10_dollar.iter_rows(named=True):
        print(
            f"  {row['part_number']:15s} @ {row['location']:5s}: "
            f"$ {row['backorder_dollar_value']:12,.2f}, "
            f"severity: {row['severity_score']:6.2f}, "
            f"fill rate: {row['fill_rate']:.3f}"
        )
    
    # Show schema
    print("\n" + "=" * 100)
    print("SCHEMA")
    print("=" * 100)
    print(result.schema)
    
    return 0


if __name__ == "__main__":
    sys.exit(main())
