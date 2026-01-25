"""Dagster assets for reorder recommendation dimension."""

import logging
from typing import TYPE_CHECKING

import polars as pl
from dagster import AssetExecutionContext, asset

from src.assets.raw_data_assets import raw_part_receipts
from src.assets.time_to_stockout_assets import time_to_stockout
from src.dimensions.reorder_recommendation import calculate_reorder_recommendation

if TYPE_CHECKING:
    from dagster import AssetExecutionContext

LOGGER = logging.getLogger(__name__)


@asset(
    group_name="dimensions",
    description="Recommend reorder when PartLeadTime > time_to_stockout",
    deps=[time_to_stockout, raw_part_receipts],
)
def reorder_recommendation(
    context: AssetExecutionContext,
    time_to_stockout: pl.DataFrame,
    raw_part_receipts: pl.DataFrame,
) -> pl.DataFrame:
    """Calculate reorder recommendation dimension.
    
    Recommends reorder when PartLeadTime > time_to_stockout per location.
    
    Args:
        context: Dagster asset execution context.
        time_to_stockout: Time to stockout DataFrame.
        raw_part_receipts: Raw part_receipts DataFrame.
        
    Returns:
        Polars DataFrame with reorder recommendations.
    """
    context.log.info("Calculating reorder recommendation dimension...")
    
    result = calculate_reorder_recommendation(time_to_stockout, raw_part_receipts)
    
    context.log.info(
        "Calculated reorder recommendations: %d part-location combinations",
        len(result),
    )
    
    result = result.with_columns(
        [
            pl.lit(context.run_id).alias("_dagster_run_id"),
            pl.lit(context.asset_key.path[-1]).alias("_asset_name"),
        ]
    )
    
    return result
