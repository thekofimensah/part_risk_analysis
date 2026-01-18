"""Time to stockout dimension: calculates days until stockout per part per location.

This module provides functions to calculate time to stockout based on current inventory
and average daily consumption rates.

Example:
    >>> from src.dimensions.time_to_stockout import calculate_time_to_stockout
    >>> import polars as pl
    >>> 
    >>> qoh_df = pl.DataFrame({
    ...     "PartNumber": ["PART1"],
    ...     "LocationDetails": [[{"Location": "LOC1", "QuantityAvailable": 100}]],
    ... })
    >>> consumption_df = pl.DataFrame({
    ...     "part_number": ["PART1"],
    ...     "location": ["LOC1"],
    ...     "avg_daily_consumption": [5.0],
    ... })
    >>> result = calculate_time_to_stockout(qoh_df, consumption_df)
    >>> print(result["days_to_stockout"][0])
    20.0
"""

import logging
from typing import Any

import polars as pl

LOGGER = logging.getLogger(__name__)


def calculate_time_to_stockout(
    qoh_history_df: pl.DataFrame,
    consumption_df: pl.DataFrame,
) -> pl.DataFrame:
    """Calculate days until stockout per part per location.
    
    Combines current inventory levels from qoh_history with average daily consumption
    rates to predict when each part will run out of stock at each location.
    
    Args:
        qoh_history_df: Polars DataFrame with qoh_history data.
            Expected columns: PartNumber, LocationDetails (struct array).
            LocationDetails should contain: Location, QuantityAvailable.
        consumption_df: Polars DataFrame from consumption_per_part_location dimension.
            Expected columns: part_number, location, avg_daily_consumption.
            
    Returns:
        Polars DataFrame with columns:
            - part_number: Part number
            - location: Location code
            - quantity_available: Current quantity available at location
            - quantity_on_hand: Current quantity on hand at location (optional)
            - avg_daily_consumption: Average daily consumption rate
            - days_to_stockout: Days until stockout (None if no consumption or already out)
            - is_out_of_stock: Boolean indicating if already out of stock (quantity <= 0)
            - has_consumption_data: Boolean indicating if consumption data exists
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
                "avg_daily_consumption": pl.Float64,
                "days_to_stockout": pl.Float64,
                "is_out_of_stock": pl.Boolean,
                "has_consumption_data": pl.Boolean,
                "datetime_updated": pl.Utf8,
            }
        )
    
    if consumption_df.is_empty():
        LOGGER.warning("Empty consumption DataFrame provided")
        return pl.DataFrame(
            schema={
                "part_number": pl.Utf8,
                "location": pl.Utf8,
                "quantity_available": pl.Int64,
                "quantity_on_hand": pl.Int64,
                "avg_daily_consumption": pl.Float64,
                "days_to_stockout": pl.Float64,
                "is_out_of_stock": pl.Boolean,
                "has_consumption_data": pl.Boolean,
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
                "avg_daily_consumption": pl.Float64,
                "days_to_stockout": pl.Float64,
                "is_out_of_stock": pl.Boolean,
                "has_consumption_data": pl.Boolean,
                "datetime_updated": pl.Utf8,
            }
        )
    
    # Flatten LocationDetails array to get per-location inventory
    # LocationDetails is a list of structs, we need to explode it
    try:
        # Explode the LocationDetails array to create one row per location
        inventory_flat = qoh_history_df.explode("LocationDetails")
        
        # Extract fields from LocationDetails struct
        # Handle both struct access patterns
        # Check struct fields to handle missing QuantityOnHand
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
        # If multiple snapshots exist, use the latest one
        # Only sort by datetime_updated if it's not empty
        if inventory["datetime_updated"].str.len_chars().max() > 0:
            inventory = (
                inventory.sort("datetime_updated", descending=True)
                .group_by(["part_number", "location"])
                .first()
            )
        else:
            # If no datetime, just take first occurrence
            inventory = inventory.group_by(["part_number", "location"]).first()
        
    except Exception as e:
        LOGGER.error("Error flattening LocationDetails: %s", e)
        # Try alternative approach: if LocationDetails is already flattened
        if "LocationDetails.Location" in qoh_history_df.columns:
            columns_to_select = [
                pl.col("PartNumber").alias("part_number"),
                pl.col("LocationDetails.Location").alias("location"),
                pl.col("LocationDetails.QuantityAvailable")
                .cast(pl.Int64)
                .alias("quantity_available"),
                pl.col("LocationDetails.QuantityOnHand")
                .cast(pl.Int64, strict=False)
                .alias("quantity_on_hand"),
            ]
            
            # Add DateTimeUpdated if it exists
            if "DateTimeUpdated" in qoh_history_df.columns:
                columns_to_select.append(
                    pl.col("DateTimeUpdated")
                    .cast(pl.Utf8, strict=False)
                    .alias("datetime_updated")
                )
            else:
                columns_to_select.append(pl.lit("").alias("datetime_updated"))
            
            inventory = qoh_history_df.select(columns_to_select)
        else:
            raise ValueError(
                f"Could not flatten LocationDetails. Error: {e}. "
                "Expected LocationDetails as struct array or LocationDetails.Location as column."
            ) from e
    
    # Join with consumption data
    result = inventory.join(
        consumption_df.select(
            [
                "part_number",
                "location",
                "avg_daily_consumption",
            ]
        ),
        on=["part_number", "location"],
        how="left",
    )
    
    # Calculate days to stockout
    result = result.with_columns(
        [
            # Mark if already out of stock (quantity <= 0)
            (pl.col("quantity_available") <= 0).alias("is_out_of_stock"),
            # Mark if consumption data exists
            pl.col("avg_daily_consumption").is_not_null().alias("has_consumption_data"),
            # Calculate days to stockout:
            # - If out of stock (quantity <= 0): 0
            # - If no consumption data: None
            # - If consumption is 0 or negative: None (won't run out)
            # - Otherwise: quantity_available / avg_daily_consumption
            pl.when(pl.col("quantity_available") <= 0)
            .then(0.0)
            .when(pl.col("avg_daily_consumption").is_null())
            .then(None)
            .when(pl.col("avg_daily_consumption") <= 0)
            .then(None)
            .otherwise(pl.col("quantity_available") / pl.col("avg_daily_consumption"))
            .alias("days_to_stockout"),
        ]
    )
    
    # Fill null quantity_on_hand with 0 if needed
    result = result.with_columns(
        [
            pl.col("quantity_on_hand").fill_null(0).cast(pl.Int64),
        ]
    )
    
    # Ensure datetime_updated is filled (use empty string if null)
    result = result.with_columns(
        [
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
            "avg_daily_consumption",
            "days_to_stockout",
            "is_out_of_stock",
            "has_consumption_data",
            "datetime_updated",
        ]
    )
    
    LOGGER.info(
        "Calculated time to stockout for %d part-location combinations",
        len(result),
    )
    
    return result
