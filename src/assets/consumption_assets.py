"""Dagster assets for consumption dimension calculation.

This module provides Dagster assets to:
1. Calculate average daily consumption per part per location from raw sales_history data

The consumption dimension is calculated by aggregating monthly consumption data
and computing average daily rates over the full period from first_date to today
(not just months with data).

Assets:
    - consumption_per_part_location: Calculates the consumption dimension from raw_sales_history
"""

import logging
from pathlib import Path

import polars as pl
from dagster import AssetExecutionContext, asset

from src.assets.raw_data_assets import raw_sales_history
from src.dimensions.consumption import calculate_consumption_per_part_location

LOGGER = logging.getLogger(__name__)


@asset(
    group_name="dimensions",
    description="Calculate average daily consumption per part per location",
    deps=[raw_sales_history],
)
def consumption_per_part_location(
    context: AssetExecutionContext, raw_sales_history: pl.DataFrame
) -> pl.DataFrame:
    """Calculate average daily consumption per part per location.
    
    Calculates consumption from the earliest available date to today, providing
    a true average daily rate over the entire period (not just months with data).
    
    Args:
        context: Dagster execution context.
        raw_sales_history: Sales history DataFrame from raw_sales_history asset.
        
    Returns:
        Polars DataFrame with consumption dimension:
            - part_number: Part number
            - location: Location code
            - total_quantity: Total quantity consumed across all months with data
            - total_days: Total days from first_date to today (inclusive)
            - avg_daily_consumption: Average daily consumption (total_quantity / total_days)
            - num_months: Number of months with consumption data
            - first_date: First date with consumption
            - last_date: Last date with consumption
    """
    if raw_sales_history.is_empty():
        LOGGER.warning("No sales_history data available for consumption calculation")
        return pl.DataFrame(
            schema={
                "part_number": pl.Utf8,
                "location": pl.Utf8,
                "total_quantity": pl.Int64,
                "total_days": pl.Int64,
                "avg_daily_consumption": pl.Float64,
                "num_months": pl.Int64,
                "first_date": pl.Utf8,
                "last_date": pl.Utf8,
            }
        )
    
    result = calculate_consumption_per_part_location(raw_sales_history)
    
    context.add_output_metadata(
        {
            "num_part_location_combinations": len(result),
            "avg_consumption_mean": round(result["avg_daily_consumption"].mean(), 4),
            "avg_consumption_median": round(result["avg_daily_consumption"].median(), 4),
            "avg_consumption_max": round(result["avg_daily_consumption"].max(), 4),
            "total_quantity_sum": int(result["total_quantity"].sum()),
        }
    )
    
    LOGGER.info(
        "Calculated consumption for %d part-location combinations",
        len(result),
    )
    
    return result
