"""Dagster definitions for parts risk scoring system."""

from dagster import Definitions, load_assets_from_modules

from src.assets import backorder_assets, inventory_assets

# Load all assets from modules
all_assets = load_assets_from_modules([inventory_assets, backorder_assets])

defs = Definitions(
    assets=all_assets,
)

