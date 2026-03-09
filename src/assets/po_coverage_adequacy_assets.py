"""Dagster assets for PO coverage adequacy dimension."""

import logging
from typing import TYPE_CHECKING

import polars as pl
from dagster import AssetExecutionContext, asset

from src.assets.consumption_assets import consumption_per_part_location
from src.assets.raw_data_assets import raw_part_receipts, raw_sales_backorders
from src.assets.supplier_reliability_assets import supplier_reliability_per_location
from src.assets.time_to_stockout_assets import time_to_stockout
from src.dimensions.po_coverage_adequacy import calculate_po_coverage_adequacy

if TYPE_CHECKING:
    from dagster import AssetExecutionContext

LOGGER = logging.getLogger(__name__)


@asset(
    group_name="dimensions",
    description="Check if existing PO covers demand gap until arrival per location",
    deps=[time_to_stockout, raw_sales_backorders, raw_part_receipts, consumption_per_part_location, supplier_reliability_per_location],
)
def po_coverage_adequacy(
    context: AssetExecutionContext,
    time_to_stockout: pl.DataFrame,
    raw_sales_backorders: pl.DataFrame,
    raw_part_receipts: pl.DataFrame,
    consumption_per_part_location: pl.DataFrame,
    supplier_reliability_per_location: pl.DataFrame,
) -> pl.DataFrame:
    """Calculate PO coverage adequacy dimension.
    
    Uses supplier reliability to widen consumption uncertainty (effective_consumption_upper_95ci).
    
    Args:
        context: Dagster asset execution context.
        time_to_stockout: Time to stockout DataFrame.
        raw_sales_backorders: Raw sales_backorders DataFrame.
        raw_part_receipts: Raw part_receipts DataFrame.
        consumption_per_part_location: Consumption dimension DataFrame.
        supplier_reliability_per_location: Supplier reliability for uncertainty in arrival.
        
    Returns:
        Polars DataFrame with PO coverage adequacy metrics.
    """
    context.log.info("Calculating PO coverage adequacy dimension...")
    
    result = calculate_po_coverage_adequacy(
        time_to_stockout,
        raw_sales_backorders,
        raw_part_receipts,
        consumption_per_part_location,
        supplier_reliability_per_location,
    )
    
    context.log.info(
        "Calculated PO coverage adequacy: %d part-location combinations",
        len(result),
    )
    
    result = result.with_columns(
        [
            pl.lit(context.run_id).alias("_dagster_run_id"),
            pl.lit(context.asset_key.path[-1]).alias("_asset_name"),
        ]
    )
    
    return result
