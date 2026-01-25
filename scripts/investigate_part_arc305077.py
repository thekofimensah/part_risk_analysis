"""Investigate part ARC305077 to understand quantity discrepancy."""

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
    """Investigate ARC305077 quantity discrepancy."""
    part_number = "ARC305077"
    location = "L9"
    
    print("=" * 100)
    print(f"INVESTIGATING: {part_number} @ {location}")
    print("=" * 100)
    
    # Load data
    print("\n1. LOADING RAW DATA")
    print("-" * 100)
    backorders_df = load_raw_data("sales_backorders")
    qoh_df = load_raw_data("qoh_history")
    
    # Filter for this part
    part_backorders = backorders_df.filter(pl.col("PartNumber") == part_number)
    part_qoh = qoh_df.filter(pl.col("PartNumber") == part_number)
    
    print(f"\nTotal backorder records for {part_number}: {len(part_backorders)}")
    print(f"Total QOH snapshots for {part_number}: {len(part_qoh)}")
    
    # Show all backorder records
    print("\n2. ALL BACKORDER RECORDS")
    print("-" * 100)
    print(part_backorders.select([
        "PartNumber",
        "Location",
        "BackOrderDollarAmount",
        "QuantityBackOrdered",
        "OrderFillRate",
        "CustomerType",
    ]))
    
    # Show L9 specifically
    print("\n3. BACKORDER RECORDS @ L9")
    print("-" * 100)
    l9_backorders = part_backorders.filter(pl.col("Location") == location)
    print(l9_backorders.select([
        "PartNumber",
        "Location",
        "BackOrderDollarAmount",
        "QuantityBackOrdered",
        "OrderFillRate",
        "CustomerType",
    ]))
    
    print(f"\nBreakdown:")
    for i, row in enumerate(l9_backorders.iter_rows(named=True), 1):
        print(
            f"  Record {i}: Qty={row['QuantityBackOrdered']:2d}, "
            f"$={row['BackOrderDollarAmount']:>12s}, "
            f"FillRate={row['OrderFillRate']:.3f}"
        )
    
    total_qty = l9_backorders["QuantityBackOrdered"].sum()
    print(f"\nSum of QuantityBackOrdered: {total_qty}")
    
    # Parse dollar amounts
    def parse_dollar(val):
        if isinstance(val, str):
            return float(val.replace("$", "").replace(",", "").strip())
        return float(val)
    
    dollar_values = [
        parse_dollar(row["BackOrderDollarAmount"])
        for row in l9_backorders.iter_rows(named=True)
    ]
    total_dollar = sum(dollar_values)
    print(f"Sum of BackOrderDollarAmount: ${total_dollar:,.2f}")
    
    # Show inventory
    print("\n4. INVENTORY DATA")
    print("-" * 100)
    part_qoh_exploded = part_qoh.explode("LocationDetails")
    l9_inventory = part_qoh_exploded.filter(
        pl.col("LocationDetails").struct.field("Location") == location
    ).sort("DateTimeUpdated", descending=True)
    
    if len(l9_inventory) > 0:
        print(f"\nL9 inventory snapshots: {len(l9_inventory)}")
        print("\nMost recent 5 snapshots:")
        recent = l9_inventory.head(5)
        for row in recent.iter_rows(named=True):
            qty_avail = row["LocationDetails"]["QuantityAvailable"]
            qty_on_hand = row["LocationDetails"].get("QuantityOnHand", 0)
            dt = row["DateTimeUpdated"]
            print(f"  {dt}: QtyAvailable={qty_avail}, QtyOnHand={qty_on_hand}")
        
        latest = l9_inventory.head(1)
        latest_qty_avail = latest["LocationDetails"].struct.field("QuantityAvailable").cast(pl.Int64)[0]
        print(f"\nMost recent QuantityAvailable: {latest_qty_avail}")
        print(f"Total backordered (from backorders): {total_qty}")
        print(f"Difference: {total_qty - abs(latest_qty_avail)}")
    
    # Calculate dimensions
    print("\n5. DIMENSION CALCULATIONS")
    print("-" * 100)
    parts_out_of_stock = calculate_parts_out_of_stock(qoh_df)
    location_priority = calculate_location_priority(backorders_df, parts_out_of_stock)
    
    arc_priority = location_priority.filter(
        (pl.col("part_number") == part_number) & (pl.col("location") == location)
    )
    
    if len(arc_priority) > 0:
        row = arc_priority.to_dicts()[0]
        print("\nLocation Priority Result:")
        print(f"  priority_score: {row['priority_score']:.2f}")
        print(f"  backorder_dollar_value: ${row['backorder_dollar_value']:,.2f}")
        print(f"  quantity_backordered: {row['quantity_backordered']}")
        print(f"  is_out_of_stock: {row['is_out_of_stock']}")
        print(f"  customer_type_priority: {row['customer_type_priority']}")
        print(f"  fill_rate_impact: {row['fill_rate_impact']:.6f}")
    
    # Explain the discrepancy
    print("\n6. EXPLANATION")
    print("-" * 100)
    print(
        f"""
The quantity_backordered = {total_qty} comes from SUMMING all backorder records
for {part_number} @ {location}. There are {len(l9_backorders)} separate backorder
records, each representing a different customer order or backorder entry.

Individual quantities: {[row['QuantityBackOrdered'] for row in l9_backorders.iter_rows(named=True)]}
Sum: {total_qty}

This is correct behavior - the dimension aggregates all backorders for a part-location
combination. If you're seeing 20 in the data, you might be looking at:
- A single backorder record (one of the 6 records)
- A filtered view
- A different location

The inventory shows QuantityAvailable = {latest_qty_avail if len(l9_inventory) > 0 else 'N/A'},
which represents the current stock level (negative means backordered). The backorder
quantity (60) represents the total quantity across all backorder records.
        """
    )
    
    return 0


if __name__ == "__main__":
    sys.exit(main())
