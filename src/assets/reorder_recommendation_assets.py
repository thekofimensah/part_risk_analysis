"""Dagster assets for reorder recommendation dimension."""

import logging
from typing import TYPE_CHECKING

import polars as pl
from dagster import AssetExecutionContext, asset

from src.assets.backorder_impact_severity_assets import backorder_impact_severity
from src.assets.expected_arrival_coverage_assets import expected_arrival_coverage
from src.assets.po_coverage_adequacy_assets import po_coverage_adequacy
from src.assets.raw_data_assets import raw_part_receipts
from src.assets.time_to_stockout_assets import time_to_stockout
from src.dimensions.reorder_recommendation import calculate_reorder_recommendation

if TYPE_CHECKING:
    from dagster import AssetExecutionContext

LOGGER = logging.getLogger(__name__)


@asset(
    group_name="dimensions",
    description="Recommend reorder when PartLeadTime > time_to_stockout; uses PO and expected arrival coverage (covered → no reorder, covered but marginal → needs_attention)",
    deps=[time_to_stockout, raw_part_receipts, po_coverage_adequacy, expected_arrival_coverage, backorder_impact_severity],
)
def reorder_recommendation(
    context: AssetExecutionContext,
    time_to_stockout: pl.DataFrame,
    raw_part_receipts: pl.DataFrame,
    po_coverage_adequacy: pl.DataFrame,
    expected_arrival_coverage: pl.DataFrame,
    backorder_impact_severity: pl.DataFrame,
) -> pl.DataFrame:
    """Calculate reorder recommendation dimension.
    
    Uses PO and expected arrival coverage for covered/no-reorder; backorder severity for
    prioritization (reorder_priority = 0.6*urgency + 0.4*severity). Backorder dollar amount
    (backorder_dollar_value) is propagated from backorder_impact_severity when available.
    
    Args:
        context: Dagster asset execution context.
        time_to_stockout: Time to stockout DataFrame.
        raw_part_receipts: Raw part_receipts DataFrame.
        po_coverage_adequacy: PO coverage adequacy dimension.
        expected_arrival_coverage: Expected arrival coverage dimension.
        backorder_impact_severity: Backorder severity (severity_score, backorder_dollar_value) for prioritization and reporting.
        
    Returns:
        Polars DataFrame with reorder recommendations, needs_attention, severity_score, reorder_priority, backorder_dollar_value.
    """
    context.log.info("Calculating reorder recommendation dimension...")
    
    result = calculate_reorder_recommendation(
        time_to_stockout,
        raw_part_receipts,
        po_coverage_adequacy,
        expected_arrival_coverage,
        backorder_impact_severity,
    )
    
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
