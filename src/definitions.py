"""Dagster definitions for raw data download and dimensions."""

from dagster import Definitions, load_assets_from_modules

from src.assets import (
    backorder_impact_severity_assets,
    consumption_assets,
    consumption_velocity_assets,
    expected_arrival_coverage_assets,
    location_priority_assets,
    parts_out_of_stock_assets,
    po_coverage_adequacy_assets,
    raw_data_assets,
    reorder_recommendation_assets,
    supplier_reliability_assets,
    time_to_stockout_assets,
)

# Load all assets from modules
all_assets = load_assets_from_modules(
    [
        raw_data_assets,
        consumption_assets,
        consumption_velocity_assets,
        time_to_stockout_assets,
        parts_out_of_stock_assets,
        location_priority_assets,
        backorder_impact_severity_assets,
        supplier_reliability_assets,
        reorder_recommendation_assets,
        po_coverage_adequacy_assets,
        expected_arrival_coverage_assets,
    ]
)

defs = Definitions(
    assets=all_assets,
)

