"""Dagster assets for location priority dimension."""

import logging
from typing import TYPE_CHECKING

import polars as pl
from dagster import AssetExecutionContext, asset

from src.assets.raw_data_assets import raw_sales_backorders
from src.assets.parts_out_of_stock_assets import parts_out_of_stock
from src.dimensions.location_priority import calculate_location_priority

if TYPE_CHECKING:
    from dagster import AssetExecutionContext

LOGGER = logging.getLogger(__name__)


@asset(
    group_name="dimensions",
    description="Calculate location priority score based on backorders per location",
    deps=[raw_sales_backorders, parts_out_of_stock],
)
def location_priority(
    context: AssetExecutionContext,
    raw_sales_backorders: pl.DataFrame,
    parts_out_of_stock: pl.DataFrame,
) -> pl.DataFrame:
    """Calculate location priority dimension.
    
    Calculates priority score based on backorder dollar value, customer type,
    and order fill rate per location.
    
    Args:
        context: Dagster asset execution context.
        raw_sales_backorders: Raw sales_backorders DataFrame.
        parts_out_of_stock: Parts out of stock DataFrame.
        
    Returns:
        Polars DataFrame with location priority metrics.
    """
    context.log.info("Calculating location priority dimension...")
    
    result = calculate_location_priority(raw_sales_backorders, parts_out_of_stock)
    
    context.log.info(
        "Calculated location priority: %d part-location combinations",
        len(result),
    )
    
    result = result.with_columns(
        [
            pl.lit(context.run_id).alias("_dagster_run_id"),
            pl.lit(context.asset_key.path[-1]).alias("_asset_name"),
        ]
    )
    
    return result
