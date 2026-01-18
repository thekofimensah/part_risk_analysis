"""Dagster definitions for raw data download and dimensions."""

from dagster import Definitions, load_assets_from_modules

from src.assets import consumption_assets, raw_data_assets, time_to_stockout_assets

# Load all assets from modules
all_assets = load_assets_from_modules(
    [
        raw_data_assets,
        consumption_assets,
        time_to_stockout_assets,
    ]
)

defs = Definitions(
    assets=all_assets,
)

