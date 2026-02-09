"""Time to stockout dimension: calculates days until stockout per part per location.

This module provides functions to calculate time to stockout based on current inventory
and average daily consumption rates.

Design Rationale:
- Combines current inventory with consumption rates to predict stockout timing, which
  is fundamental for inventory planning and reorder decisions.
- Location-specific calculation is essential because inventory levels and consumption
  rates vary by location, making location-specific predictions critical.
- Uses QuantityAvailable for days-to-stockout; TotalAvailability is exposed for reference
  (combined on-hand + available + make). QuantityAvailable accounts for reserved inventory.
- Simple division formula (quantity / consumption rate) provides straightforward,
  interpretable predictions.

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
    rates to predict when each part will run out of stock at each location. This is
    a fundamental metric for inventory planning and reorder decisions.
    
    Design Rationale:
    - Simple Formula: Uses straightforward division: `days_to_stockout = quantity_available / avg_daily_consumption`.
      This provides an easily interpretable prediction that directly answers "when will we run out?"
    - QuantityAvailable for stockout: Uses QuantityAvailable (not TotalAvailability) because
      it accounts for reserved/allocated inventory. TotalAvailability is exposed as
      total_availability for reference (on-hand + available + make).
    - Location-Specific: Calculates per location because:
      * Inventory levels vary by location
      * Consumption rates vary by location (from consumption dimension)
      * Stockout predictions are location-specific (a part may run out at one location
        but not another)
    - Edge Cases:
      * Already out of stock (quantity <= 0): Returns 0.0 days (immediate stockout)
      * No consumption data: Returns None (cannot predict)
      * Zero/negative consumption: Returns None (won't run out)
    - Most Recent Snapshot: Uses the most recent inventory snapshot per part-location
      to ensure current predictions (inventory data may have multiple snapshots over time).
    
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
            - total_availability: Total availability at location (LocationDetails.TotalAvailability)
            - avg_daily_consumption: Average daily consumption rate
            - days_to_stockout: Days until stockout (None if no consumption or already out)
            - days_to_stockout_pessimistic: Pessimistic estimate (upper consumption → sooner stockout; Section 3)
            - days_to_stockout_lower_95ci: Lower bound of 95% prediction interval (worst case)
            - days_to_stockout_upper_95ci: Upper bound of 95% prediction interval (best case)
            - is_out_of_stock: Boolean indicating if already out of stock (quantity <= 0)
            - has_consumption_data: Boolean indicating if consumption data exists
            - consumption_std_error: Standard error of consumption estimate
            - consumption_data_quality_score: Data quality score (0-100) from consumption dimension
            - consumption_confidence_level: Confidence level ("high", "medium", "low", "insufficient")
            - has_sufficient_consumption_data: Boolean indicating if consumption has sufficient data (≥3 months)
            - consumption_last_date: Last date with consumption/sales data for this part-location (YYYY-MM-DD)
            - datetime_updated: Most recent inventory snapshot timestamp
    """
    if qoh_history_df.is_empty():
        LOGGER.warning("Empty qoh_history DataFrame provided")
        return pl.DataFrame(
            schema={
                "part_number": pl.Utf8,
                "location": pl.Utf8,
                "quantity_available": pl.Int64,
                "total_availability": pl.Int64,
                "avg_daily_consumption": pl.Float64,
                "days_to_stockout": pl.Float64,
                "days_to_stockout_pessimistic": pl.Float64,
                "days_to_stockout_lower_95ci": pl.Float64,
                "days_to_stockout_upper_95ci": pl.Float64,
                "is_out_of_stock": pl.Boolean,
                "has_consumption_data": pl.Boolean,
                "consumption_std_error": pl.Float64,
                "consumption_data_quality_score": pl.Float64,
                "consumption_confidence_level": pl.Utf8,
                "has_sufficient_consumption_data": pl.Boolean,
                "consumption_last_date": pl.Utf8,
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
                "total_availability": pl.Int64,
                "avg_daily_consumption": pl.Float64,
                "days_to_stockout": pl.Float64,
                "days_to_stockout_pessimistic": pl.Float64,
                "days_to_stockout_lower_95ci": pl.Float64,
                "days_to_stockout_upper_95ci": pl.Float64,
                "is_out_of_stock": pl.Boolean,
                "has_consumption_data": pl.Boolean,
                "consumption_std_error": pl.Float64,
                "consumption_data_quality_score": pl.Float64,
                "consumption_confidence_level": pl.Utf8,
                "has_sufficient_consumption_data": pl.Boolean,
                "consumption_last_date": pl.Utf8,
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
                "total_availability": pl.Int64,
                "avg_daily_consumption": pl.Float64,
                "days_to_stockout": pl.Float64,
                "days_to_stockout_pessimistic": pl.Float64,
                "days_to_stockout_lower_95ci": pl.Float64,
                "days_to_stockout_upper_95ci": pl.Float64,
                "is_out_of_stock": pl.Boolean,
                "has_consumption_data": pl.Boolean,
                "consumption_std_error": pl.Float64,
                "consumption_data_quality_score": pl.Float64,
                "consumption_confidence_level": pl.Utf8,
                "has_sufficient_consumption_data": pl.Boolean,
                "consumption_last_date": pl.Utf8,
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
        # Check struct fields to handle missing TotalAvailability
        struct_fields = inventory_flat["LocationDetails"].struct.fields
        
        columns_to_add = [
            pl.col("PartNumber").alias("part_number"),
            pl.col("LocationDetails").struct.field("Location").alias("location"),
            pl.col("LocationDetails")
            .struct.field("QuantityAvailable")
            .cast(pl.Int64)
            .alias("quantity_available"),
        ]
        
        # Add TotalAvailability if it exists in struct, otherwise use 0
        if "TotalAvailability" in struct_fields:
            columns_to_add.append(
                pl.col("LocationDetails")
                .struct.field("TotalAvailability")
                .cast(pl.Int64, strict=False)
                .alias("total_availability")
            )
        else:
            columns_to_add.append(pl.lit(0).cast(pl.Int64).alias("total_availability"))
        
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
                "total_availability",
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
                pl.col("LocationDetails.TotalAvailability")
                .cast(pl.Int64, strict=False)
                .alias("total_availability"),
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
    
    # Join with consumption data (including sophisticated metrics and last date)
    result = inventory.join(
        consumption_df.select(
            [
                "part_number",
                "location",
                "avg_daily_consumption",
                "avg_daily_consumption_lower_95ci",
                "avg_daily_consumption_upper_95ci",
                "consumption_std_error",
                "data_quality_score",
                "confidence_level",
                "has_sufficient_data",
                "last_date",
            ]
        ),
        on=["part_number", "location"],
        how="left",
    )
    
    # Calculate days to stockout and prediction intervals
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
            # Lower bound / pessimistic: quantity / upper_ci (worst case; Section 3)
            pl.when(
                (pl.col("quantity_available") > 0)
                & (pl.col("avg_daily_consumption_upper_95ci").is_not_null())
                & (pl.col("avg_daily_consumption_upper_95ci") > 0)
            )
            .then(pl.col("quantity_available") / pl.col("avg_daily_consumption_upper_95ci"))
            .otherwise(None)
            .alias("days_to_stockout_lower_95ci"),
            pl.when(
                (pl.col("quantity_available") > 0)
                & (pl.col("avg_daily_consumption_lower_95ci").is_not_null())
                & (pl.col("avg_daily_consumption_lower_95ci") > 0)
            )
            .then(pl.col("quantity_available") / pl.col("avg_daily_consumption_lower_95ci"))
            .otherwise(None)
            .alias("days_to_stockout_upper_95ci"),
        ]
    )
    
    # Fill null total_availability with 0 if needed
    result = result.with_columns(
        [
            pl.col("total_availability").fill_null(0).cast(pl.Int64),
        ]
    )
    
    # Ensure datetime_updated is filled (use empty string if null)
    result = result.with_columns(
        [
            pl.col("datetime_updated").fill_null("").cast(pl.Utf8),
        ]
    )
    
    # Pessimistic = lower_95ci (same formula); fill nulls
    result = result.with_columns(
        pl.col("days_to_stockout_lower_95ci").alias("days_to_stockout_pessimistic")
    )
    result = result.with_columns([
        pl.col("days_to_stockout_lower_95ci").fill_null(pl.col("days_to_stockout")),
        pl.col("days_to_stockout_pessimistic").fill_null(pl.col("days_to_stockout")),
        pl.col("days_to_stockout_upper_95ci").fill_null(pl.col("days_to_stockout")),
        pl.col("consumption_std_error").fill_null(0.0),
        pl.col("data_quality_score").fill_null(0.0),
        pl.col("confidence_level").fill_null("insufficient"),
        pl.col("has_sufficient_data").fill_null(False),
    ])
    
    # Rename consumption quality columns and last date for clarity
    result = result.rename({
        "data_quality_score": "consumption_data_quality_score",
        "confidence_level": "consumption_confidence_level",
        "has_sufficient_data": "has_sufficient_consumption_data",
        "last_date": "consumption_last_date",
    })
    
    # Fill null consumption_last_date (no consumption data)
    result = result.with_columns(
        pl.col("consumption_last_date").fill_null("").cast(pl.Utf8)
    )
    
    # Select final columns in correct order
    result = result.select(
        [
            "part_number",
            "location",
            "quantity_available",
            "total_availability",
            "avg_daily_consumption",
            "days_to_stockout",
            "days_to_stockout_pessimistic",
            "days_to_stockout_lower_95ci",
            "days_to_stockout_upper_95ci",
            "is_out_of_stock",
            "has_consumption_data",
            "consumption_std_error",
            "consumption_data_quality_score",
            "consumption_confidence_level",
            "has_sufficient_consumption_data",
            "consumption_last_date",
            "datetime_updated",
        ]
    )
    
    LOGGER.info(
        "Calculated time to stockout for %d part-location combinations",
        len(result),
    )
    
    return result
