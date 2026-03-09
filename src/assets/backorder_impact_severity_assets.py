"""Dagster assets for backorder impact severity dimension."""

import logging
from typing import TYPE_CHECKING

import polars as pl
from dagster import AssetExecutionContext, asset

from src.assets.raw_data_assets import raw_sales_backorders
from src.assets.location_priority_assets import location_priority
from src.dimensions.backorder_impact_severity import calculate_backorder_impact_severity

if TYPE_CHECKING:
    from dagster import AssetExecutionContext

LOGGER = logging.getLogger(__name__)


@asset(
    group_name="dimensions",
    description="Calculate backorder impact severity per location (uses location_priority when available)",
    deps=[raw_sales_backorders, location_priority],
)
def backorder_impact_severity(
    context: AssetExecutionContext,
    raw_sales_backorders: pl.DataFrame,
    location_priority: pl.DataFrame,
) -> pl.DataFrame:
    """Calculate backorder impact severity dimension.
    
    Uses location_priority as input: same backorder dollar amount is weighted higher
    at higher-priority locations.
    
    Args:
        context: Dagster asset execution context.
        raw_sales_backorders: Raw sales_backorders DataFrame.
        location_priority: Location priority dimension (priority_score used to weight severity).
        
    Returns:
        Polars DataFrame with backorder impact severity metrics.
    """
    context.log.info("Calculating backorder impact severity dimension...")
    
    result = calculate_backorder_impact_severity(raw_sales_backorders, location_priority)
    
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
