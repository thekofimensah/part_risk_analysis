"""Dagster assets for part receipts data loading."""

import logging
from typing import Any, Dict

import polars as pl
from dagster import AssetExecutionContext, asset

from src.assets.config import ElasticsearchAssetConfig
from src.config import ElasticsearchConfig, LOGGER
from src.elasticsearch_client import ElasticsearchClient

LOGGER = logging.getLogger(__name__)


@asset(
    group_name="part_receipts",
    description="Load part receipts data from part_receipts index",
)
def part_receipts(
    context: AssetExecutionContext, config: ElasticsearchAssetConfig
) -> pl.DataFrame:
    """Load part receipts data from part_receipts index.

    Returns:
        Polars DataFrame with part receipt records (inventory received from suppliers).
    """
    es_config = ElasticsearchConfig(
        host=config.elasticsearch_host,
        port=config.elasticsearch_port,
        username=config.elasticsearch_username,
        password=config.elasticsearch_password,
    )
    client = ElasticsearchClient(es_config)

    LOGGER.info("Loading part receipts data from part_receipts")
    query: Dict[str, Any] = {
        "query": {"match_all": {}},
    }
    receipt_docs = client.query_index("part_receipts", query)

    if not receipt_docs:
        LOGGER.warning("No part receipt documents found")
        return pl.DataFrame()

    df = pl.DataFrame(receipt_docs)
    context.add_output_metadata(
        {
            "num_records": len(df),
            "columns": df.columns,
        }
    )
    LOGGER.info("Loaded %d part receipt records", len(df))
    return df

