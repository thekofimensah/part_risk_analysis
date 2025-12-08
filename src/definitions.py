"""Dagster definitions for parts risk scoring system."""

from dagster import Definitions, load_assets_from_modules

from src.assets import (
    backorder_assets,
    dimension_assets,
    inventory_assets,
    part_receipts_assets,
    sales_history_assets,
)

# Load all assets from modules
all_assets = load_assets_from_modules(
    [
        inventory_assets,
        backorder_assets,
        sales_history_assets,
        part_receipts_assets,
        dimension_assets,
    ]
)

defs = Definitions(
    assets=all_assets,
)

