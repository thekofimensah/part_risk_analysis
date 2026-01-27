"""Investigate a specific part-location combination in the raw data."""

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
    """Investigate a specific part-location combination."""
    if len(sys.argv) < 3:
        print("Usage: python scripts/investigate_part_location.py <part_number> <location>")
        print("Example: python scripts/investigate_part_location.py WWU981984 L9")
        return 1
    
    part_number = sys.argv[1]
    location = sys.argv[2]
    
    print(f"Investigating: {part_number} @ {location}")
    print("=" * 100)
    
    # Load qoh_history
    print("\n1. QOH_HISTORY DATA (Raw Inventory)")
    print("-" * 100)
    qoh_df = load_raw_data("qoh_history")
    
    # Filter for this part
    part_qoh = qoh_df.filter(pl.col("PartNumber") == part_number)
    print(f"\nTotal records for part {part_number}: {len(part_qoh)}")
    
    if len(part_qoh) > 0:
        print("\nAll inventory snapshots for this part:")
        print(part_qoh.select([
            "PartNumber",
            "DateTimeUpdated",
            "QuantityAvailable",
            "TotalAvailability",
            "LocationDetails",
        ]))
        
        # Explode LocationDetails to see per-location data
        print("\n" + "=" * 100)
        print("LOCATION DETAILS (Exploded)")
        print("-" * 100)
        
        try:
            part_qoh_exploded = part_qoh.explode("LocationDetails")
            location_data = part_qoh_exploded.filter(
                pl.col("LocationDetails").struct.field("Location") == location
            )
            
            if len(location_data) > 0:
                print(f"\nRecords for location {location}: {len(location_data)}")
                location_flat = location_data.with_columns([
                    pl.col("PartNumber").alias("part_number"),
                    pl.col("LocationDetails").struct.field("Location").alias("location"),
                    pl.col("LocationDetails").struct.field("QuantityAvailable").cast(pl.Int64).alias("qty_available"),
                    pl.col("LocationDetails").struct.field("QuantityOnHand").cast(pl.Int64, strict=False).alias("qty_on_hand"),
                    pl.col("DateTimeUpdated").cast(pl.Utf8).alias("datetime_updated"),
                ]).select([
                    "part_number",
                    "location",
                    "qty_available",
                    "qty_total_availability",
                    "datetime_updated",
                ])
                print(location_flat.sort("datetime_updated", descending=True))
                
                # Show most recent
                most_recent = location_flat.sort("datetime_updated", descending=True).head(1)
                if len(most_recent) > 0:
                    row = most_recent.to_dicts()[0]
                    print(f"\nMost recent snapshot:")
                    print(f"  DateTime: {row['datetime_updated']}")
                    print(f"  Quantity Available: {row['qty_available']}")
                    print(f"  Total Availability: {row['qty_total_availability']}")
            else:
                print(f"\nNo records found for location {location}")
                print("\nAvailable locations for this part:")
                all_locations = part_qoh_exploded.select([
                    pl.col("LocationDetails").struct.field("Location").alias("location"),
                    pl.col("LocationDetails").struct.field("QuantityAvailable").cast(pl.Int64).alias("qty_available"),
                ]).unique()
                print(all_locations)
        except Exception as e:
            print(f"Error exploding LocationDetails: {e}")
            print("\nRaw LocationDetails structure:")
            print(part_qoh.select(["PartNumber", "LocationDetails"]).head(3))
    else:
        print(f"No records found for part {part_number}")
    
    # Load sales_history
    print("\n" + "=" * 100)
    print("2. SALES_HISTORY DATA (Consumption)")
    print("-" * 100)
    sales_df = load_raw_data("sales_history")
    
    part_sales = sales_df.filter(
        (pl.col("PartNumber") == part_number) & (pl.col("Location") == location)
    )
    print(f"\nTotal consumption records: {len(part_sales)}")
    
    if len(part_sales) > 0:
        print("\nAll consumption records:")
        print(part_sales.select([
            "Date",
            "PartNumber",
            "Location",
            "Quantity",
            "Type",
        ]).sort("Date", descending=True))
        
        # Calculate consumption dimension
        print("\n" + "=" * 100)
        print("3. CONSUMPTION DIMENSION")
        print("-" * 100)
        consumption_df = calculate_consumption_per_part_location(sales_df)
        part_consumption = consumption_df.filter(
            (pl.col("part_number") == part_number) & (pl.col("location") == location)
        )
        
        if len(part_consumption) > 0:
            print("\nConsumption dimension for this part-location:")
            print(part_consumption)
        else:
            print("\nNo consumption dimension data for this part-location")
    else:
        print(f"No consumption records found for {part_number} @ {location}")
    
    # Calculate time_to_stockout
    print("\n" + "=" * 100)
    print("4. TIME TO STOCKOUT CALCULATION")
    print("-" * 100)
    consumption_df = calculate_consumption_per_part_location(sales_df)
    stockout_df = calculate_time_to_stockout(qoh_df, consumption_df)
    
    part_stockout = stockout_df.filter(
        (pl.col("part_number") == part_number) & (pl.col("location") == location)
    )
    
    if len(part_stockout) > 0:
        print("\nTime to stockout result:")
        print(part_stockout)
        
        row = part_stockout.to_dicts()[0]
        print(f"\nDetails:")
        print(f"  Quantity Available: {row['quantity_available']}")
        print(f"  Total Availability: {row['total_availability']}")
        print(f"  Avg Daily Consumption: {row['avg_daily_consumption']}")
        print(f"  Days to Stockout: {row['days_to_stockout']}")
        print(f"  Is Out of Stock: {row['is_out_of_stock']}")
        print(f"  Has Consumption Data: {row['has_consumption_data']}")
        print(f"  DateTime Updated: {row['datetime_updated']}")
        
        if row['days_to_stockout'] is not None:
            print(f"\nCalculation: {row['quantity_available']} / {row['avg_daily_consumption']} = {row['days_to_stockout']:.2f} days")
    else:
        print(f"\nNo time to stockout data for {part_number} @ {location}")
    
    return 0


if __name__ == "__main__":
    sys.exit(main())
