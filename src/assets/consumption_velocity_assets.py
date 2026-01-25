"""Dagster assets for consumption velocity dimension."""

import logging
from typing import TYPE_CHECKING

import polars as pl
from dagster import AssetExecutionContext, asset

from src.assets.raw_data_assets import raw_sales_history
from src.dimensions.consumption_velocity import calculate_consumption_velocity

if TYPE_CHECKING:
    from dagster import AssetExecutionContext

LOGGER = logging.getLogger(__name__)


@asset(
    group_name="dimensions",
    description="Calculate monthly consumption rate and trend per part per location",
    deps=[raw_sales_history],
)
def consumption_velocity(
    context: AssetExecutionContext, raw_sales_history: pl.DataFrame
) -> pl.DataFrame:
    """Calculate consumption velocity dimension.
    
    Calculates monthly consumption rate and trend (increasing/decreasing) per part
    per location based on historical sales data.
    
    Args:
        context: Dagster asset execution context.
        raw_sales_history: Raw sales_history DataFrame from raw_sales_history asset.
        
    Returns:
        Polars DataFrame with columns:
            - part_number: Part number
            - location: Location code
            - avg_monthly_consumption: Average monthly consumption
            - consumption_trend: Trend indicator ("increasing", "decreasing", "stable", "insufficient_data")
            - num_months: Number of months with consumption data
            - first_date: First date with consumption
            - last_date: Last date with consumption
            - recent_avg_consumption: Average consumption in last 3 months
            - previous_avg_consumption: Average consumption in 3 months before that
    """
    context.log.info("Calculating consumption velocity dimension...")
    
    if raw_sales_history.is_empty():
        context.log.warning("Empty raw_sales_history DataFrame provided")
        return pl.DataFrame(
            schema={
                "part_number": pl.Utf8,
                "location": pl.Utf8,
                "avg_monthly_consumption": pl.Float64,
                "consumption_trend": pl.Utf8,
                "num_months": pl.Int64,
                "first_date": pl.Utf8,
                "last_date": pl.Utf8,
                "recent_avg_consumption": pl.Float64,
                "previous_avg_consumption": pl.Float64,
            }
        )
    
    result = calculate_consumption_velocity(raw_sales_history)
    
    context.log.info(
        "Calculated consumption velocity: %d part-location combinations",
        len(result),
    )
    
    # Add metadata
    result = result.with_columns(
        [
            pl.lit(context.run_id).alias("_dagster_run_id"),
            pl.lit(context.asset_key.path[-1]).alias("_asset_name"),
        ]
    )
    
    return result
