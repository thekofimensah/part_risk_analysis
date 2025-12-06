"""Dagster assets for inventory data loading and stockout dimension."""

import logging

import polars as pl
from dagster import AssetExecutionContext, asset

from src.assets.config import ElasticsearchAssetConfig
from src.config import ElasticsearchConfig, LOGGER
from src.dimensions.stockout import calculate_stockouts
from src.elasticsearch_client import ElasticsearchClient

LOGGER = logging.getLogger(__name__)


@asset(
    group_name="inventory",
    description="Load latest inventory snapshots from qoh_history index",
)
def latest_inventory(
    context: AssetExecutionContext, config: ElasticsearchAssetConfig
) -> pl.DataFrame:
    """Load the latest inventory snapshot for each part from qoh_history.

    Returns:
        Polars DataFrame with latest inventory data per part.
    """
    es_config = ElasticsearchConfig(
        host=config.elasticsearch_host,
        port=config.elasticsearch_port,
        username=config.elasticsearch_username,
        password=config.elasticsearch_password,
    )
    client = ElasticsearchClient(es_config)

    LOGGER.info("Loading latest inventory data from qoh_history")
    inventory_docs = client.get_latest_inventory()

    if not inventory_docs:
        LOGGER.warning("No inventory documents found")
        return pl.DataFrame()

    # Convert to Polars DataFrame
    df = pl.DataFrame(inventory_docs)
    context.add_output_metadata(
        {
            "num_parts": len(df),
            "columns": df.columns,
        }
    )
    LOGGER.info("Loaded %d inventory records", len(df))
    return df


@asset(
    group_name="dimensions",
    description="Calculate which parts are out of stock right now",
    deps=[latest_inventory],
)
def parts_out_of_stock(
    context: AssetExecutionContext, latest_inventory: pl.DataFrame
) -> pl.DataFrame:
    """Calculate parts that are currently out of stock.

    A part is out of stock if QuantityAvailable <= 0 at any location.

    Returns:
        Polars DataFrame with stockout records (part_number, location, quantities).
    """
    if latest_inventory.is_empty():
        LOGGER.warning("No inventory data available for stockout calculation")
        return pl.DataFrame(
            schema={
                "part_number": pl.Utf8,
                "location": pl.Utf8,
                "quantity_available": pl.Int64,
                "quantity_on_hand": pl.Int64,
                "description": pl.Utf8,
                "sku": pl.Utf8,
                "datetime_updated": pl.Utf8,
            }
        )

    # Convert DataFrame back to list of dicts for processing
    inventory_docs = latest_inventory.to_dicts()

    # Calculate stockouts
    stockout_records = calculate_stockouts(inventory_docs)

    if not stockout_records:
        LOGGER.info("No parts are currently out of stock")
        return pl.DataFrame(
            schema={
                "part_number": pl.Utf8,
                "location": pl.Utf8,
                "quantity_available": pl.Int64,
                "quantity_on_hand": pl.Int64,
                "description": pl.Utf8,
                "sku": pl.Utf8,
                "datetime_updated": pl.Utf8,
            }
        )

    # Convert to DataFrame
    stockout_data = [
        {
            "part_number": r.part_number,
            "location": r.location,
            "quantity_available": r.quantity_available,
            "quantity_on_hand": r.quantity_on_hand,
            "description": r.description,
            "sku": r.sku,
            "datetime_updated": r.datetime_updated,
        }
        for r in stockout_records
    ]

    df = pl.DataFrame(stockout_data)
    context.add_output_metadata(
        {
            "num_stockouts": len(df),
            "unique_parts": df["part_number"].n_unique(),
            "unique_locations": df["location"].n_unique(),
        }
    )
    LOGGER.info("Identified %d stockout records for %d unique parts", len(df), df["part_number"].n_unique())
    return df

