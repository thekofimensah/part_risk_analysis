"""Dagster assets for expected arrival coverage dimension."""

import logging
from typing import TYPE_CHECKING

import polars as pl
from dagster import AssetExecutionContext, asset

from src.assets.consumption_assets import consumption_per_part_location
from src.assets.raw_data_assets import raw_sales_backorders
from src.assets.supplier_reliability_assets import supplier_reliability_per_location
from src.assets.time_to_stockout_assets import time_to_stockout
from src.dimensions.expected_arrival_coverage import calculate_expected_arrival_coverage

if TYPE_CHECKING:
    from dagster import AssetExecutionContext

LOGGER = logging.getLogger(__name__)


@asset(
    group_name="dimensions",
    description="Check if expected PO arrivals will cover demand per location",
    deps=[time_to_stockout, raw_sales_backorders, consumption_per_part_location, supplier_reliability_per_location],
)
def expected_arrival_coverage(
    context: AssetExecutionContext,
    time_to_stockout: pl.DataFrame,
    raw_sales_backorders: pl.DataFrame,
    consumption_per_part_location: pl.DataFrame,
    supplier_reliability_per_location: pl.DataFrame,
) -> pl.DataFrame:
    """Calculate expected arrival coverage dimension.
    
    Uses supplier reliability to widen consumption uncertainty (effective_consumption_upper_95ci).
    
    Args:
        context: Dagster asset execution context.
        time_to_stockout: Time to stockout DataFrame.
        raw_sales_backorders: Raw sales_backorders DataFrame.
        consumption_per_part_location: Consumption dimension DataFrame.
        supplier_reliability_per_location: Supplier reliability (reliability_score) for uncertainty.
        
    Returns:
        Polars DataFrame with expected arrival coverage metrics.
    """
    context.log.info("Calculating expected arrival coverage dimension...")
    
    result = calculate_expected_arrival_coverage(
        time_to_stockout,
        raw_sales_backorders,
        consumption_per_part_location,
        supplier_reliability_per_location,
    )
    
    context.log.info(
        "Calculated expected arrival coverage: %d part-location combinations",
        len(result),
    )
    
    result = result.with_columns(
        [
            pl.lit(context.run_id).alias("_dagster_run_id"),
            pl.lit(context.asset_key.path[-1]).alias("_asset_name"),
        ]
    )
    
    return result
