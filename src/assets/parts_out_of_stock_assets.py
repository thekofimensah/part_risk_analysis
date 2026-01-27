"""Dagster assets for parts out of stock dimension."""

import logging
from typing import TYPE_CHECKING

import polars as pl
from dagster import AssetExecutionContext, asset

from src.assets.raw_data_assets import raw_qoh_history
from src.dimensions.parts_out_of_stock import calculate_parts_out_of_stock

if TYPE_CHECKING:
    from dagster import AssetExecutionContext

LOGGER = logging.getLogger(__name__)


@asset(
    group_name="dimensions",
    description="Identify parts that are out of stock (QuantityAvailable <= 0) per location",
    deps=[raw_qoh_history],
)
def parts_out_of_stock(
    context: AssetExecutionContext, raw_qoh_history: pl.DataFrame
) -> pl.DataFrame:
    """Calculate parts out of stock dimension.
    
    Identifies parts with QuantityAvailable <= 0 at each location based on
    the most recent inventory snapshot.
    
    Args:
        context: Dagster asset execution context.
        raw_qoh_history: Raw qoh_history DataFrame from raw_qoh_history asset.
        
    Returns:
        Polars DataFrame with columns:
            - part_number: Part number
            - location: Location code
            - quantity_available: Current quantity available (<= 0 for out of stock)
            - total_availability: Total availability at location (LocationDetails.TotalAvailability)
            - datetime_updated: Most recent inventory snapshot timestamp
    """
    context.log.info("Calculating parts out of stock dimension...")
    
    if raw_qoh_history.is_empty():
        context.log.warning("Empty raw_qoh_history DataFrame provided")
        return pl.DataFrame(
            schema={
                "part_number": pl.Utf8,
                "location": pl.Utf8,
                "quantity_available": pl.Int64,
                "total_availability": pl.Int64,
                "datetime_updated": pl.Utf8,
            }
        )
    
    result = calculate_parts_out_of_stock(raw_qoh_history)
    
    context.log.info(
        "Calculated parts out of stock: %d part-location combinations",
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
