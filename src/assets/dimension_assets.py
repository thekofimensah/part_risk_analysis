"""Dagster assets for dimension calculations."""

import logging
from typing import Any

import polars as pl
from dagster import AssetExecutionContext, asset

from src.assets.backorder_assets import current_backorders
from src.assets.inventory_assets import latest_inventory, parts_out_of_stock
from src.assets.part_receipts_assets import part_receipts
from src.assets.sales_history_assets import sales_history
from src.dimensions.backorder_impact_severity import (
    BackorderImpactSeverityRecord,
    calculate_backorder_impact_severity,
)
from src.dimensions.consumption_velocity import (
    ConsumptionVelocityRecord,
    calculate_consumption_velocity,
)
from src.dimensions.expected_arrival_coverage import (
    ExpectedArrivalCoverageRecord,
    calculate_expected_arrival_coverage,
)
from src.dimensions.location_priority import (
    LocationPriorityRecord,
    calculate_location_priority,
)
from src.dimensions.po_coverage_adequacy import (
    POCoverageAdequacyRecord,
    calculate_po_coverage_adequacy,
)
from src.dimensions.reorder_recommendation import (
    ReorderRecommendationRecord,
    calculate_reorder_recommendation,
)
from src.dimensions.supplier_reliability import (
    SupplierReliabilityRecord,
    calculate_supplier_reliability,
)
from src.dimensions.time_to_stockout import (
    TimeToStockoutRecord,
    calculate_time_to_stockout,
)

LOGGER = logging.getLogger(__name__)


@asset(
    group_name="dimensions",
    description="Calculate consumption velocity per part per location",
    deps=[sales_history],
)
def consumption_velocity(
    context: AssetExecutionContext, sales_history: pl.DataFrame
) -> pl.DataFrame:
    """Calculate consumption velocity (monthly consumption rate and trend) per location.

    Returns:
        Polars DataFrame with consumption velocity records.
    """
    if sales_history.is_empty():
        LOGGER.warning("No sales history data available")
        return pl.DataFrame()

    history_docs = sales_history.to_dicts()
    records = calculate_consumption_velocity(history_docs)

    if not records:
        return pl.DataFrame(
            schema={
                "part_number": pl.Utf8,
                "location": pl.Utf8,
                "monthly_consumption": pl.Float64,
                "consumption_trend": pl.Utf8,
                "avg_monthly_consumption": pl.Float64,
            }
        )

    df = pl.DataFrame(
        [
            {
                "part_number": r.part_number,
                "location": r.location,
                "monthly_consumption": r.monthly_consumption,
                "consumption_trend": r.consumption_trend,
                "avg_monthly_consumption": r.avg_monthly_consumption,
            }
            for r in records
        ]
    )
    context.add_output_metadata({"num_records": len(df)})
    return df


@asset(
    group_name="dimensions",
    description="Calculate time to stockout per part per location",
    deps=[latest_inventory, consumption_velocity],
)
def time_to_stockout(
    context: AssetExecutionContext,
    latest_inventory: pl.DataFrame,
    consumption_velocity: pl.DataFrame,
) -> pl.DataFrame:
    """Calculate when parts will run out of stock per location.

    Returns:
        Polars DataFrame with time to stockout records.
    """
    if latest_inventory.is_empty():
        LOGGER.warning("No inventory data available")
        return pl.DataFrame()

    inventory_docs = latest_inventory.to_dicts()
    cv_records = consumption_velocity.to_dicts() if not consumption_velocity.is_empty() else []
    records = calculate_time_to_stockout(inventory_docs, cv_records)

    if not records:
        return pl.DataFrame(
            schema={
                "part_number": pl.Utf8,
                "location": pl.Utf8,
                "quantity_available": pl.Int64,
                "daily_consumption": pl.Float64,
                "days_to_stockout": pl.Float64,
            }
        )

    df = pl.DataFrame(
        [
            {
                "part_number": r.part_number,
                "location": r.location,
                "quantity_available": r.quantity_available,
                "daily_consumption": r.daily_consumption,
                "days_to_stockout": r.days_to_stockout,
            }
            for r in records
        ]
    )
    context.add_output_metadata({"num_records": len(df)})
    return df


@asset(
    group_name="dimensions",
    description="Calculate reorder recommendations when lead time exceeds time to stockout",
    deps=[time_to_stockout, part_receipts],
)
def reorder_recommendation(
    context: AssetExecutionContext,
    time_to_stockout: pl.DataFrame,
    part_receipts: pl.DataFrame,
) -> pl.DataFrame:
    """Calculate reorder recommendations per part per location.

    Returns:
        Polars DataFrame with reorder recommendation records.
    """
    if time_to_stockout.is_empty():
        LOGGER.warning("No time to stockout data available")
        return pl.DataFrame()

    tts_records = time_to_stockout.to_dicts()
    receipt_docs = part_receipts.to_dicts() if not part_receipts.is_empty() else []
    records = calculate_reorder_recommendation(tts_records, receipt_docs)

    if not records:
        return pl.DataFrame(
            schema={
                "part_number": pl.Utf8,
                "location": pl.Utf8,
                "recommend_reorder": pl.Boolean,
                "time_to_stockout": pl.Float64,
                "part_lead_time": pl.Float64,
                "urgency_score": pl.Float64,
            }
        )

    df = pl.DataFrame(
        [
            {
                "part_number": r.part_number,
                "location": r.location,
                "recommend_reorder": r.recommend_reorder,
                "time_to_stockout": r.time_to_stockout,
                "part_lead_time": r.part_lead_time,
                "urgency_score": r.urgency_score,
            }
            for r in records
        ]
    )
    context.add_output_metadata({"num_records": len(df), "recommendations": df.filter(pl.col("recommend_reorder")).height})
    return df


@asset(
    group_name="dimensions",
    description="Calculate location priority based on backorder dollar value, customer type, and fill rate",
    deps=[current_backorders, parts_out_of_stock],
)
def location_priority(
    context: AssetExecutionContext,
    current_backorders: pl.DataFrame,
    parts_out_of_stock: pl.DataFrame,
) -> pl.DataFrame:
    """Calculate location priority per part per location.

    Returns:
        Polars DataFrame with location priority records.
    """
    if current_backorders.is_empty():
        LOGGER.warning("No backorder data available")
        return pl.DataFrame()

    backorder_docs = current_backorders.to_dicts()
    stockout_records = parts_out_of_stock.to_dicts() if not parts_out_of_stock.is_empty() else []
    records = calculate_location_priority(backorder_docs, stockout_records)

    if not records:
        return pl.DataFrame(
            schema={
                "part_number": pl.Utf8,
                "location": pl.Utf8,
                "priority_score": pl.Float64,
                "backorder_dollar_value": pl.Float64,
                "customer_type_priority": pl.Float64,
                "fill_rate_impact": pl.Float64,
            }
        )

    df = pl.DataFrame(
        [
            {
                "part_number": r.part_number,
                "location": r.location,
                "priority_score": r.priority_score,
                "backorder_dollar_value": r.backorder_dollar_value,
                "customer_type_priority": r.customer_type_priority,
                "fill_rate_impact": r.fill_rate_impact,
            }
            for r in records
        ]
    )
    context.add_output_metadata({"num_records": len(df)})
    return df


@asset(
    group_name="dimensions",
    description="Calculate backorder impact severity per location",
    deps=[current_backorders],
)
def backorder_impact_severity(
    context: AssetExecutionContext, current_backorders: pl.DataFrame
) -> pl.DataFrame:
    """Calculate backorder impact severity per part per location.

    Returns:
        Polars DataFrame with backorder impact severity records.
    """
    if current_backorders.is_empty():
        LOGGER.warning("No backorder data available")
        return pl.DataFrame()

    backorder_docs = current_backorders.to_dicts()
    records = calculate_backorder_impact_severity(backorder_docs)

    if not records:
        return pl.DataFrame(
            schema={
                "part_number": pl.Utf8,
                "location": pl.Utf8,
                "severity_score": pl.Float64,
                "backorder_dollar_value": pl.Float64,
                "customer_type": pl.Utf8,
                "fill_rate": pl.Float64,
                "quantity_backordered": pl.Int64,
            }
        )

    df = pl.DataFrame(
        [
            {
                "part_number": r.part_number,
                "location": r.location,
                "severity_score": r.severity_score,
                "backorder_dollar_value": r.backorder_dollar_value,
                "customer_type": r.customer_type,
                "fill_rate": r.fill_rate,
                "quantity_backordered": r.quantity_backordered,
            }
            for r in records
        ]
    )
    context.add_output_metadata({"num_records": len(df)})
    return df


@asset(
    group_name="dimensions",
    description="Calculate supplier reliability per location",
    deps=[part_receipts],
)
def supplier_reliability_per_location(
    context: AssetExecutionContext, part_receipts: pl.DataFrame
) -> pl.DataFrame:
    """Calculate supplier reliability per part per location.

    Returns:
        Polars DataFrame with supplier reliability records.
    """
    if part_receipts.is_empty():
        LOGGER.warning("No part receipt data available")
        return pl.DataFrame()

    receipt_docs = part_receipts.to_dicts()
    records = calculate_supplier_reliability(receipt_docs)

    if not records:
        return pl.DataFrame(
            schema={
                "part_number": pl.Utf8,
                "location": pl.Utf8,
                "supplier": pl.Utf8,
                "reliability_score": pl.Float64,
                "avg_lead_time": pl.Float64,
                "lead_time_variance": pl.Float64,
                "on_time_delivery_rate": pl.Float64,
            }
        )

    df = pl.DataFrame(
        [
            {
                "part_number": r.part_number,
                "location": r.location,
                "supplier": r.supplier,
                "reliability_score": r.reliability_score,
                "avg_lead_time": r.avg_lead_time,
                "lead_time_variance": r.lead_time_variance,
                "on_time_delivery_rate": r.on_time_delivery_rate,
            }
            for r in records
        ]
    )
    context.add_output_metadata({"num_records": len(df)})
    return df


@asset(
    group_name="dimensions",
    description="Calculate PO coverage adequacy - does existing PO cover demand gap until arrival?",
    deps=[time_to_stockout, part_receipts, current_backorders, consumption_velocity],
)
def po_coverage_adequacy(
    context: AssetExecutionContext,
    time_to_stockout: pl.DataFrame,
    part_receipts: pl.DataFrame,
    current_backorders: pl.DataFrame,
    consumption_velocity: pl.DataFrame,
) -> pl.DataFrame:
    """Calculate PO coverage adequacy per part per location.

    Returns:
        Polars DataFrame with PO coverage adequacy records.
    """
    if time_to_stockout.is_empty():
        LOGGER.warning("No time to stockout data available")
        return pl.DataFrame()

    tts_records = time_to_stockout.to_dicts()
    receipt_docs = part_receipts.to_dicts() if not part_receipts.is_empty() else []
    backorder_docs = current_backorders.to_dicts() if not current_backorders.is_empty() else []
    cv_records = consumption_velocity.to_dicts() if not consumption_velocity.is_empty() else []

    records = calculate_po_coverage_adequacy(tts_records, receipt_docs, backorder_docs, cv_records)

    if not records:
        return pl.DataFrame(
            schema={
                "part_number": pl.Utf8,
                "location": pl.Utf8,
                "coverage_adequate": pl.Boolean,
                "outstanding_po_quantity": pl.Int64,
                "days_until_arrival": pl.Float64,
                "consumption_until_arrival": pl.Float64,
                "coverage_ratio": pl.Float64,
            }
        )

    df = pl.DataFrame(
        [
            {
                "part_number": r.part_number,
                "location": r.location,
                "coverage_adequate": r.coverage_adequate,
                "outstanding_po_quantity": r.outstanding_po_quantity,
                "days_until_arrival": r.days_until_arrival,
                "consumption_until_arrival": r.consumption_until_arrival,
                "coverage_ratio": r.coverage_ratio,
            }
            for r in records
        ]
    )
    context.add_output_metadata({"num_records": len(df), "adequate_coverage": df.filter(pl.col("coverage_adequate")).height})
    return df


@asset(
    group_name="dimensions",
    description="Calculate expected arrival coverage - will expected PO arrivals cover demand?",
    deps=[time_to_stockout, current_backorders, consumption_velocity],
)
def expected_arrival_coverage(
    context: AssetExecutionContext,
    time_to_stockout: pl.DataFrame,
    current_backorders: pl.DataFrame,
    consumption_velocity: pl.DataFrame,
) -> pl.DataFrame:
    """Calculate expected arrival coverage per part per location.

    Returns:
        Polars DataFrame with expected arrival coverage records.
    """
    if time_to_stockout.is_empty():
        LOGGER.warning("No time to stockout data available")
        return pl.DataFrame()

    tts_records = time_to_stockout.to_dicts()
    backorder_docs = current_backorders.to_dicts() if not current_backorders.is_empty() else []
    cv_records = consumption_velocity.to_dicts() if not consumption_velocity.is_empty() else []

    records = calculate_expected_arrival_coverage(tts_records, backorder_docs, cv_records)

    if not records:
        return pl.DataFrame(
            schema={
                "part_number": pl.Utf8,
                "location": pl.Utf8,
                "will_cover_demand": pl.Boolean,
                "days_until_arrival": pl.Float64,
                "arrival_quantity": pl.Int64,
                "consumption_until_arrival": pl.Float64,
                "coverage_ratio": pl.Float64,
            }
        )

    df = pl.DataFrame(
        [
            {
                "part_number": r.part_number,
                "location": r.location,
                "will_cover_demand": r.will_cover_demand,
                "days_until_arrival": r.days_until_arrival,
                "arrival_quantity": r.arrival_quantity,
                "consumption_until_arrival": r.consumption_until_arrival,
                "coverage_ratio": r.coverage_ratio,
            }
            for r in records
        ]
    )
    context.add_output_metadata({"num_records": len(df), "will_cover": df.filter(pl.col("will_cover_demand")).height})
    return df

