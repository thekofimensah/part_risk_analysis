"""Dagster assets for sales history data loading."""

import logging
from typing import Any, Dict

import polars as pl
from dagster import AssetExecutionContext, asset

from src.assets.config import ElasticsearchAssetConfig
from src.config import ElasticsearchConfig, LOGGER
from src.elasticsearch_client import ElasticsearchClient

LOGGER = logging.getLogger(__name__)


@asset(
    group_name="sales_history",
    description="Load sales history (consumption) data from sales_history index",
)
def sales_history(
    context: AssetExecutionContext, config: ElasticsearchAssetConfig
) -> pl.DataFrame:
    """Load sales history data from sales_history index.

    Returns:
        Polars DataFrame with sales history records (monthly consumption by location).
    """
    es_config = ElasticsearchConfig(
        host=config.elasticsearch_host,
        port=config.elasticsearch_port,
        username=config.elasticsearch_username,
        password=config.elasticsearch_password,
    )
    client = ElasticsearchClient(es_config)

    LOGGER.info("Loading sales history data from sales_history")
    query: Dict[str, Any] = {
        "query": {"match_all": {}},
    }
    history_docs = client.query_index("sales_history", query)

    if not history_docs:
        LOGGER.warning("No sales history documents found")
        return pl.DataFrame()

    df = pl.DataFrame(history_docs)
    context.add_output_metadata(
        {
            "num_records": len(df),
            "columns": df.columns,
        }
    )
    LOGGER.info("Loaded %d sales history records", len(df))
    return df

