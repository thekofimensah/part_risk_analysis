"""Show sample data from supplier_reliability_per_location dimension.

All calculations are per part per location per supplier (location-specific).
Note: If Location column is missing from part_receipts data, calculations
may be per part-supplier only (not per location).
"""

import sys
from pathlib import Path

# Add project root to path
project_root = Path(__file__).parent.parent
sys.path.insert(0, str(project_root))

import polars as pl

from src.dimensions.supplier_reliability_per_location import (
    calculate_supplier_reliability_per_location,
)
from src.exploration import load_raw_data


def main():
    """Load data and show supplier_reliability_per_location dimension sample."""
    pl.Config.set_tbl_cols(-1)  # Show all columns, no "..." truncation
    print("Loading part_receipts data...")
    try:
        receipts_df = load_raw_data("part_receipts")
        print(f"✓ Loaded {len(receipts_df):,} records from part_receipts")
    except FileNotFoundError as e:
        print(f"✗ Error: {e}")
        print("\nPlease materialize raw_part_receipts first:")
        print("  dagster asset materialize -f src/definitions.py --select raw_part_receipts")
        return 1
    
    print("\nCalculating supplier_reliability_per_location dimension...")
    result = calculate_supplier_reliability_per_location(receipts_df)
    print(f"✓ Calculated reliability for {len(result):,} part-location-supplier combinations")
    
    print("\n" + "=" * 100)
    print("SAMPLE DATA - supplier_reliability_per_location")
    print("=" * 100)
    
    if len(result) == 0:
        print("\n⚠ No supplier reliability data available (may need valid lead time data)")
        return 0
    
    # Show first 10 rows
    print("\nFirst 10 rows:")
    print(result.head(10))
    
    # Show summary statistics
    print("\n" + "=" * 100)
    print("SUMMARY STATISTICS")
    print("=" * 100)
    print(f"\nTotal part-location-supplier combinations: {len(result):,}")
    
    if len(result) > 0:
        print(f"\nReliability score statistics:")
        print(f"  Mean: {result['reliability_score'].mean():.2f}")
        print(f"  Median: {result['reliability_score'].median():.2f}")
        print(f"  Min: {result['reliability_score'].min():.2f}")
        print(f"  Max: {result['reliability_score'].max():.2f}")
        
        print(f"\nAverage lead time statistics:")
        print(f"  Mean: {result['avg_lead_time'].mean():.2f} days")
        print(f"  Median: {result['avg_lead_time'].median():.2f} days")
        print(f"  Min: {result['avg_lead_time'].min():.2f} days")
        print(f"  Max: {result['avg_lead_time'].max():.2f} days")
        
        print(f"\nOn-time delivery rate statistics:")
        print(f"  Mean: {result['on_time_delivery_rate'].mean():.3f}")
        print(f"  Median: {result['on_time_delivery_rate'].median():.3f}")
        print(f"  Min: {result['on_time_delivery_rate'].min():.3f}")
        print(f"  Max: {result['on_time_delivery_rate'].max():.3f}")
        
        print(f"\nTotal receipts: {result['total_receipts'].sum():,}")
        print(f"Average receipts per combination: {result['total_receipts'].mean():.2f}")
    
    # Show top 10 most reliable suppliers
    print("\n" + "=" * 100)
    print("TOP 10 MOST RELIABLE SUPPLIERS")
    print("=" * 100)
    top_10_reliable = result.sort("reliability_score", descending=True).head(10)
    for row in top_10_reliable.iter_rows(named=True):
        print(
            f"  {row['part_number']:15s} @ {row['location']:5s} from {row['supplier']:15s}: "
            f"reliability: {row['reliability_score']:6.2f}, "
            f"lead time: {row['avg_lead_time']:6.2f} days, "
            f"on-time: {row['on_time_delivery_rate']:.3f}, "
            f"receipts: {row['total_receipts']:3d}"
        )
    
    # Show top 10 least reliable suppliers
    print("\n" + "=" * 100)
    print("TOP 10 LEAST RELIABLE SUPPLIERS")
    print("=" * 100)
    bottom_10_reliable = result.sort("reliability_score").head(10)
    for row in bottom_10_reliable.iter_rows(named=True):
        print(
            f"  {row['part_number']:15s} @ {row['location']:5s} from {row['supplier']:15s}: "
            f"reliability: {row['reliability_score']:6.2f}, "
            f"lead time: {row['avg_lead_time']:6.2f} days, "
            f"on-time: {row['on_time_delivery_rate']:.3f}, "
            f"receipts: {row['total_receipts']:3d}"
        )
    
    # Show by supplier (aggregated)
    print("\n" + "=" * 100)
    print("RELIABILITY BY SUPPLIER (aggregated)")
    print("=" * 100)
    by_supplier = result.group_by("supplier").agg([
        pl.col("part_number").count().alias("part_number_count"),
        pl.col("reliability_score").mean().alias("reliability_score"),
        pl.col("avg_lead_time").mean().alias("avg_lead_time"),
        pl.col("on_time_delivery_rate").mean().alias("on_time_delivery_rate"),
        pl.col("total_receipts").sum().alias("total_receipts"),
    ]).sort("reliability_score", descending=True).head(10)
    
    for row in by_supplier.iter_rows(named=True):
        print(
            f"  {row['supplier']:20s}: "
            f"avg reliability: {row['reliability_score']:6.2f}, "
            f"avg lead time: {row['avg_lead_time']:6.2f} days, "
            f"avg on-time: {row['on_time_delivery_rate']:.3f}, "
            f"{row['part_number_count']:3d} parts, "
            f"{row['total_receipts']:5d} receipts"
        )
    
    # Show schema
    print("\n" + "=" * 100)
    print("SCHEMA")
    print("=" * 100)
    print(result.schema)
    
    return 0


if __name__ == "__main__":
    sys.exit(main())
