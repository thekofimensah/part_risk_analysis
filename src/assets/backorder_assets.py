"""Dagster assets for backorder data loading."""

import logging
from typing import Any, Dict

import polars as pl
from dagster import AssetExecutionContext, asset

from src.assets.config import ElasticsearchAssetConfig
from src.config import ElasticsearchConfig, LOGGER
from src.elasticsearch_client import ElasticsearchClient

LOGGER = logging.getLogger(__name__)


@asset(
    group_name="backorders",
    description="Load current backorders from sales_backorders index",
)
def current_backorders(
    context: AssetExecutionContext, config: ElasticsearchAssetConfig
) -> pl.DataFrame:
    """Load current backorder data from sales_backorders index.

    Returns:
        Polars DataFrame with backorder records.
    """
    es_config = ElasticsearchConfig(
        host=config.elasticsearch_host,
        port=config.elasticsearch_port,
        username=config.elasticsearch_username,
        password=config.elasticsearch_password,
    )
    client = ElasticsearchClient(es_config)

    LOGGER.info("Loading backorder data from sales_backorders")
    query: Dict[str, Any] = {
        "query": {"match_all": {}},
    }
    backorder_docs = client.query_index("sales_backorders", query)

    if not backorder_docs:
        LOGGER.warning("No backorder documents found")
        return pl.DataFrame()

    df = pl.DataFrame(backorder_docs)
    context.add_output_metadata(
        {
            "num_backorders": len(df),
            "columns": df.columns,
        }
    )
    LOGGER.info("Loaded %d backorder records", len(df))
    return df

