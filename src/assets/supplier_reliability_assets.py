"""Dagster assets for supplier reliability per location dimension."""

import logging
from typing import TYPE_CHECKING

import polars as pl
from dagster import AssetExecutionContext, asset

from src.assets.raw_data_assets import raw_part_receipts
from src.dimensions.supplier_reliability_per_location import (
    calculate_supplier_reliability_per_location,
)

if TYPE_CHECKING:
    from dagster import AssetExecutionContext

LOGGER = logging.getLogger(__name__)


@asset(
    group_name="dimensions",
    description="Calculate supplier reliability metrics per location",
    deps=[raw_part_receipts],
)
def supplier_reliability_per_location(
    context: AssetExecutionContext, raw_part_receipts: pl.DataFrame
) -> pl.DataFrame:
    """Calculate supplier reliability per location dimension.
    
    Calculates supplier performance metrics (lead time variance, on-time delivery rate)
    per location.
    
    Args:
        context: Dagster asset execution context.
        raw_part_receipts: Raw part_receipts DataFrame.
        
    Returns:
        Polars DataFrame with supplier reliability metrics.
    """
    context.log.info("Calculating supplier reliability per location dimension...")
    
    result = calculate_supplier_reliability_per_location(raw_part_receipts)
    
    context.log.info(
        "Calculated supplier reliability: %d part-location-supplier combinations",
        len(result),
    )
    
    result = result.with_columns(
        [
            pl.lit(context.run_id).alias("_dagster_run_id"),
            pl.lit(context.asset_key.path[-1]).alias("_asset_name"),
        ]
    )
    
    return result
