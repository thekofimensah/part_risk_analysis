"""Dagster assets for backorder impact severity dimension."""

import logging
from typing import TYPE_CHECKING

import polars as pl
from dagster import AssetExecutionContext, asset

from src.assets.raw_data_assets import raw_sales_backorders
from src.dimensions.backorder_impact_severity import calculate_backorder_impact_severity

if TYPE_CHECKING:
    from dagster import AssetExecutionContext

LOGGER = logging.getLogger(__name__)


@asset(
    group_name="dimensions",
    description="Calculate backorder impact severity per location",
    deps=[raw_sales_backorders],
)
def backorder_impact_severity(
    context: AssetExecutionContext, raw_sales_backorders: pl.DataFrame
) -> pl.DataFrame:
    """Calculate backorder impact severity dimension.
    
    Calculates severity of backorders based on dollar value, customer type,
    and fill rate per location.
    
    Args:
        context: Dagster asset execution context.
        raw_sales_backorders: Raw sales_backorders DataFrame.
        
    Returns:
        Polars DataFrame with backorder impact severity metrics.
    """
    context.log.info("Calculating backorder impact severity dimension...")
    
    result = calculate_backorder_impact_severity(raw_sales_backorders)
    
    context.log.info(
        "Calculated backorder impact severity: %d part-location combinations",
        len(result),
    )
    
    result = result.with_columns(
        [
            pl.lit(context.run_id).alias("_dagster_run_id"),
            pl.lit(context.asset_key.path[-1]).alias("_asset_name"),
        ]
    )
    
    return result
