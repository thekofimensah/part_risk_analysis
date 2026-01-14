"""Show sample data from consumption_per_part_location dimension."""

import sys
from pathlib import Path

# Add project root to path
project_root = Path(__file__).parent.parent
sys.path.insert(0, str(project_root))

from src.dimensions.consumption import calculate_consumption_per_part_location
from src.exploration import load_raw_data


def main():
    """Load sales_history data and show consumption dimension sample."""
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
