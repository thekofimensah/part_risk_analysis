"""Dagster assets for time to stockout dimension calculation.

This module provides Dagster assets to:
1. Calculate days until stockout per part per location based on current inventory
   and average daily consumption rates.

The time to stockout dimension combines inventory levels from qoh_history with
consumption rates to predict when parts will run out of stock at each location.

Assets:
    - time_to_stockout: Calculates days until stockout from raw_qoh_history and
                        consumption_per_part_location
"""

import logging

import polars as pl
from dagster import AssetExecutionContext, asset

from src.assets.consumption_assets import consumption_per_part_location
from src.assets.raw_data_assets import raw_qoh_history
from src.dimensions.time_to_stockout import calculate_time_to_stockout

LOGGER = logging.getLogger(__name__)


@asset(
    group_name="dimensions",
    description="Calculate days until stockout per part per location",
    deps=[raw_qoh_history, consumption_per_part_location],
)
def time_to_stockout(
    context: AssetExecutionContext,
    raw_qoh_history: pl.DataFrame,
    consumption_per_part_location: pl.DataFrame,
) -> pl.DataFrame:
    """Calculate days until stockout per part per location.
    
    Combines current inventory levels from qoh_history with average daily consumption
    rates to predict when each part will run out of stock at each location.
    
    Args:
        context: Dagster execution context.
        raw_qoh_history: Inventory DataFrame from raw_qoh_history asset.
        consumption_per_part_location: Consumption dimension DataFrame from
                                       consumption_per_part_location asset.
        
    Returns:
        Polars DataFrame with time to stockout dimension:
            - part_number: Part number
            - location: Location code
            - quantity_available: Current quantity available at location
            - total_availability: Total availability at location (LocationDetails.TotalAvailability)
            - avg_daily_consumption: Average daily consumption rate
            - days_to_stockout: Days until stockout (None if no consumption or already out)
            - days_to_stockout_lower_95ci: Lower bound of 95% prediction interval (worst case)
            - days_to_stockout_upper_95ci: Upper bound of 95% prediction interval (best case)
            - is_out_of_stock: Boolean indicating if already out of stock
            - has_consumption_data: Boolean indicating if consumption data exists
            - consumption_std_error: Standard error of consumption estimate
            - consumption_data_quality_score: Data quality score (0-100) from consumption dimension
            - consumption_confidence_level: Confidence level ("high", "medium", "low", "insufficient")
            - has_sufficient_consumption_data: Boolean indicating if consumption has sufficient data (≥3 months)
            - datetime_updated: Most recent inventory snapshot timestamp
    """
    if raw_qoh_history.is_empty():
        LOGGER.warning("No qoh_history data available for time to stockout calculation")
        return pl.DataFrame(
            schema={
                "part_number": pl.Utf8,
                "location": pl.Utf8,
                "quantity_available": pl.Int64,
                "total_availability": pl.Int64,
                "avg_daily_consumption": pl.Float64,
                "days_to_stockout": pl.Float64,
                "days_to_stockout_lower_95ci": pl.Float64,
                "days_to_stockout_upper_95ci": pl.Float64,
                "is_out_of_stock": pl.Boolean,
                "has_consumption_data": pl.Boolean,
                "consumption_std_error": pl.Float64,
                "consumption_data_quality_score": pl.Float64,
                "consumption_confidence_level": pl.Utf8,
                "has_sufficient_consumption_data": pl.Boolean,
                "datetime_updated": pl.Utf8,
            }
        )
    
    if consumption_per_part_location.is_empty():
        LOGGER.warning("No consumption data available for time to stockout calculation")
        return pl.DataFrame(
            schema={
                "part_number": pl.Utf8,
                "location": pl.Utf8,
                "quantity_available": pl.Int64,
                "total_availability": pl.Int64,
                "avg_daily_consumption": pl.Float64,
                "days_to_stockout": pl.Float64,
                "days_to_stockout_lower_95ci": pl.Float64,
                "days_to_stockout_upper_95ci": pl.Float64,
                "is_out_of_stock": pl.Boolean,
                "has_consumption_data": pl.Boolean,
                "consumption_std_error": pl.Float64,
                "consumption_data_quality_score": pl.Float64,
                "consumption_confidence_level": pl.Utf8,
                "has_sufficient_consumption_data": pl.Boolean,
                "datetime_updated": pl.Utf8,
            }
        )
    
    result = calculate_time_to_stockout(raw_qoh_history, consumption_per_part_location)
    
    # Calculate summary statistics for metadata
    out_of_stock_count = result.filter(pl.col("is_out_of_stock")).height
    no_consumption_count = result.filter(~pl.col("has_consumption_data")).height
    valid_stockout = result.filter(
        (pl.col("days_to_stockout").is_not_null()) & (pl.col("days_to_stockout") > 0)
    )
    
    context.add_output_metadata(
        {
            "num_part_location_combinations": len(result),
            "out_of_stock_count": out_of_stock_count,
            "no_consumption_data_count": no_consumption_count,
            "avg_days_to_stockout": (
                round(valid_stockout["days_to_stockout"].mean(), 2)
                if len(valid_stockout) > 0
                else None
            ),
            "median_days_to_stockout": (
                round(valid_stockout["days_to_stockout"].median(), 2)
                if len(valid_stockout) > 0
                else None
            ),
            "min_days_to_stockout": (
                round(valid_stockout["days_to_stockout"].min(), 2)
                if len(valid_stockout) > 0
                else None
            ),
        }
    )
    
    LOGGER.info(
        "Calculated time to stockout for %d part-location combinations "
        "(%d out of stock, %d without consumption data)",
        len(result),
        out_of_stock_count,
        no_consumption_count,
    )
    
    return result
