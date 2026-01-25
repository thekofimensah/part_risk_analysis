"""Calculate parts out of stock dimension.

Identifies which parts are currently out of stock (QuantityAvailable <= 0) at any location.

Design Rationale:
- This dimension provides a simple, critical alert for immediate stockout situations.
- Uses QuantityAvailable (not QuantityOnHand) because available quantity accounts for
  reserved/allocated inventory, providing a more accurate picture of what's actually
  available for sale.
- Location-specific identification ensures alerts are actionable (knowing which location
  needs restocking is essential for operations).
- Uses most recent snapshot per part-location to ensure current status.
"""

import logging
from datetime import datetime

import polars as pl

LOGGER = logging.getLogger(__name__)


def calculate_parts_out_of_stock(qoh_history_df: pl.DataFrame) -> pl.DataFrame:
    """Calculate parts out of stock per location.
    
    Identifies parts with QuantityAvailable <= 0 at each location. This dimension provides
    a critical alert for immediate stockout situations that require urgent attention.
    
    Design Rationale:
    - QuantityAvailable vs QuantityOnHand: Uses QuantityAvailable because it accounts for
      reserved/allocated inventory, providing a more accurate picture of what's actually
      available for sale. A part may have QuantityOnHand > 0 but QuantityAvailable <= 0
      if inventory is reserved for existing orders.
    - Location-Specific: Identifies stockouts per location because restocking decisions
      are location-specific. A part may be out of stock at one location but available at
      another, requiring different actions.
    - Most Recent Snapshot: Uses the most recent inventory snapshot per part-location to
      ensure current status (inventory data may have multiple snapshots over time).
    - Simple Threshold: Uses <= 0 threshold for clarity - any non-positive available
      quantity indicates a stockout situation.
    
    Args:
        qoh_history_df: Polars DataFrame from raw_qoh_history asset.
            Expected columns: PartNumber, LocationDetails (struct array).
            LocationDetails should contain: Location, QuantityAvailable, QuantityOnHand.
            
    Returns:
        Polars DataFrame with columns:
            - part_number: Part number
            - location: Location code
            - quantity_available: Current quantity available at location (<= 0 for out of stock)
            - quantity_on_hand: Current quantity on hand at location
            - datetime_updated: Most recent inventory snapshot timestamp
    """
    if qoh_history_df.is_empty():
        LOGGER.warning("Empty qoh_history DataFrame provided")
        return pl.DataFrame(
            schema={
                "part_number": pl.Utf8,
                "location": pl.Utf8,
                "quantity_available": pl.Int64,
                "quantity_on_hand": pl.Int64,
                "datetime_updated": pl.Utf8,
            }
        )
    
    # Check if LocationDetails column exists
    if "LocationDetails" not in qoh_history_df.columns:
        LOGGER.error("LocationDetails column not found in qoh_history DataFrame")
        return pl.DataFrame(
            schema={
                "part_number": pl.Utf8,
                "location": pl.Utf8,
                "quantity_available": pl.Int64,
                "quantity_on_hand": pl.Int64,
                "datetime_updated": pl.Utf8,
            }
        )
    
    # Flatten LocationDetails array to get per-location inventory
    try:
        # Explode the LocationDetails array to create one row per location
        inventory_flat = qoh_history_df.explode("LocationDetails")
        
        # Extract fields from LocationDetails struct
        struct_fields = inventory_flat["LocationDetails"].struct.fields
        
        columns_to_add = [
            pl.col("PartNumber").alias("part_number"),
            pl.col("LocationDetails").struct.field("Location").alias("location"),
            pl.col("LocationDetails")
            .struct.field("QuantityAvailable")
            .cast(pl.Int64)
            .alias("quantity_available"),
        ]
        
        # Add QuantityOnHand if it exists in struct, otherwise use 0
        if "QuantityOnHand" in struct_fields:
            columns_to_add.append(
                pl.col("LocationDetails")
                .struct.field("QuantityOnHand")
                .cast(pl.Int64, strict=False)
                .alias("quantity_on_hand")
            )
        else:
            columns_to_add.append(pl.lit(0).cast(pl.Int64).alias("quantity_on_hand"))
        
        # Add DateTimeUpdated if it exists
        if "DateTimeUpdated" in inventory_flat.columns:
            columns_to_add.append(
                pl.col("DateTimeUpdated").cast(pl.Utf8, strict=False).alias("datetime_updated")
            )
        else:
            columns_to_add.append(pl.lit("").alias("datetime_updated"))
        
        inventory = inventory_flat.with_columns(columns_to_add).select(
            [
                "part_number",
                "location",
                "quantity_available",
                "quantity_on_hand",
                "datetime_updated",
            ]
        )
        
        # Get the most recent inventory snapshot per part-location
        if inventory["datetime_updated"].str.len_chars().max() > 0:
            inventory = (
                inventory.sort("datetime_updated", descending=True)
                .group_by(["part_number", "location"])
                .first()
            )
        else:
            inventory = inventory.group_by(["part_number", "location"]).first()
        
    except Exception as e:
        LOGGER.error("Error flattening LocationDetails: %s", e)
        raise ValueError(
            f"Could not flatten LocationDetails. Error: {e}. "
            "Expected LocationDetails as struct array."
        ) from e
    
    # Filter for out of stock items (quantity_available <= 0)
    result = inventory.filter(pl.col("quantity_available") <= 0)
    
    # Fill null quantity_on_hand with 0 if needed
    result = result.with_columns(
        [
            pl.col("quantity_on_hand").fill_null(0).cast(pl.Int64),
            pl.col("datetime_updated").fill_null("").cast(pl.Utf8),
        ]
    )
    
    # Select final columns in correct order
    result = result.select(
        [
            "part_number",
            "location",
            "quantity_available",
            "quantity_on_hand",
            "datetime_updated",
        ]
    )
    
    LOGGER.info(
        "Calculated parts out of stock: %d part-location combinations",
        len(result),
    )
    
    return result
