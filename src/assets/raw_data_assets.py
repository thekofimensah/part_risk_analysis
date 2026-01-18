"""Dagster assets for downloading raw data samples from Elasticsearch to Parquet files."""

import logging
from pathlib import Path
from typing import Any, Dict

import polars as pl
from dagster import AssetExecutionContext, Config, asset

from src.assets.config import ElasticsearchAssetConfig
from src.config import ElasticsearchConfig, LOGGER
from src.elasticsearch_client import ElasticsearchClient

LOGGER = logging.getLogger(__name__)


class RawDataDownloadConfig(ElasticsearchAssetConfig):
    """Configuration for raw data download assets."""

    max_documents: int = 1_000_000  # Very high limit to download all data (effectively unlimited)
    output_dir: str = "data/raw"
    scroll_size: int = 10000  # max allowed by Elasticsearch


def _ensure_output_dir(output_dir: str) -> Path:
    """Ensure output directory exists.
    
    Args:
        output_dir: Path to output directory.
        
    Returns:
        Path object for the output directory.
    """
    path = Path(output_dir)
    path.mkdir(parents=True, exist_ok=True)
    return path


def _save_to_parquet(df: pl.DataFrame, filepath: Path, index_name: str) -> None:
    """Save DataFrame to Parquet file.
    
    Args:
        df: Polars DataFrame to save.
        filepath: Path to output file.
        index_name: Name of the index (for logging).
    """
    try:
        df.write_parquet(filepath, compression="snappy")
        file_size_mb = filepath.stat().st_size / (1024 * 1024)
        LOGGER.info(
            "Saved %d records from %s to %s (%.2f MB)",
            len(df),
            index_name,
            filepath,
            file_size_mb,
        )
    except Exception as e:
        LOGGER.error("Failed to save Parquet file %s: %s", filepath, e)
        raise


@asset(
    group_name="raw_data",
    description="Download large sample from qoh_history index to Parquet file",
)
def raw_qoh_history(
    context: AssetExecutionContext, config: RawDataDownloadConfig
) -> pl.DataFrame:
    """Download large sample from qoh_history index and save to Parquet.
    
    Args:
        context: Dagster execution context.
        config: Configuration for download.
        
    Returns:
        Polars DataFrame with downloaded data.
    """
    es_config = ElasticsearchConfig(
        host=config.elasticsearch_host,
        port=config.elasticsearch_port,
        username=config.elasticsearch_username,
        password=config.elasticsearch_password,
    )
    client = ElasticsearchClient(es_config)
    
    output_dir = _ensure_output_dir(config.output_dir)
    filepath = output_dir / "qoh_history_sample.parquet"
    
    LOGGER.info(
        "Downloading up to %d documents from qoh_history index...",
        config.max_documents,
    )
    
    query: Dict[str, Any] = {"query": {"match_all": {}}}
    documents = client.scroll_index(
        index_name="qoh_history",
        query=query,
        max_documents=config.max_documents,
        scroll_size=config.scroll_size,
    )
    
    if not documents:
        LOGGER.warning("No documents found in qoh_history")
        return pl.DataFrame()
    
    df = pl.DataFrame(documents, strict=False)
    _save_to_parquet(df, filepath, "qoh_history")
    
    context.add_output_metadata(
        {
            "num_records": len(df),
            "output_file": str(filepath),
            "file_size_mb": round(filepath.stat().st_size / (1024 * 1024), 2),
            "columns": df.columns,
        }
    )
    
    LOGGER.info("Downloaded %d records from qoh_history", len(df))
    return df


@asset(
    group_name="raw_data",
    description="Download large sample from sales_backorders index to Parquet file",
)
def raw_sales_backorders(
    context: AssetExecutionContext, config: RawDataDownloadConfig
) -> pl.DataFrame:
    """Download large sample from sales_backorders index and save to Parquet.
    
    Args:
        context: Dagster execution context.
        config: Configuration for download.
        
    Returns:
        Polars DataFrame with downloaded data.
    """
    es_config = ElasticsearchConfig(
        host=config.elasticsearch_host,
        port=config.elasticsearch_port,
        username=config.elasticsearch_username,
        password=config.elasticsearch_password,
    )
    client = ElasticsearchClient(es_config)
    
    output_dir = _ensure_output_dir(config.output_dir)
    filepath = output_dir / "sales_backorders_sample.parquet"
    
    LOGGER.info(
        "Downloading up to %d documents from sales_backorders index...",
        config.max_documents,
    )
    
    query: Dict[str, Any] = {"query": {"match_all": {}}}
    documents = client.scroll_index(
        index_name="sales_backorders",
        query=query,
        max_documents=config.max_documents,
        scroll_size=config.scroll_size,
    )
    
    if not documents:
        LOGGER.warning("No documents found in sales_backorders")
        return pl.DataFrame()
    
    df = pl.DataFrame(documents, strict=False)
    _save_to_parquet(df, filepath, "sales_backorders")
    
    context.add_output_metadata(
        {
            "num_records": len(df),
            "output_file": str(filepath),
            "file_size_mb": round(filepath.stat().st_size / (1024 * 1024), 2),
            "columns": df.columns,
        }
    )
    
    LOGGER.info("Downloaded %d records from sales_backorders", len(df))
    return df


@asset(
    group_name="raw_data",
    description="Download large sample from sales_history index to Parquet file",
)
def raw_sales_history(
    context: AssetExecutionContext, config: RawDataDownloadConfig
) -> pl.DataFrame:
    """Download large sample from sales_history index and save to Parquet.
    
    Args:
        context: Dagster execution context.
        config: Configuration for download.
        
    Returns:
        Polars DataFrame with downloaded data.
    """
    es_config = ElasticsearchConfig(
        host=config.elasticsearch_host,
        port=config.elasticsearch_port,
        username=config.elasticsearch_username,
        password=config.elasticsearch_password,
    )
    client = ElasticsearchClient(es_config)
    
    output_dir = _ensure_output_dir(config.output_dir)
    filepath = output_dir / "sales_history_sample.parquet"
    
    LOGGER.info(
        "Downloading up to %d documents from sales_history index...",
        config.max_documents,
    )
    
    query: Dict[str, Any] = {"query": {"match_all": {}}}
    documents = client.scroll_index(
        index_name="sales_history",
        query=query,
        max_documents=config.max_documents,
        scroll_size=config.scroll_size,
    )
    
    if not documents:
        LOGGER.warning("No documents found in sales_history")
        return pl.DataFrame()
    
    df = pl.DataFrame(documents, strict=False)
    _save_to_parquet(df, filepath, "sales_history")
    
    context.add_output_metadata(
        {
            "num_records": len(df),
            "output_file": str(filepath),
            "file_size_mb": round(filepath.stat().st_size / (1024 * 1024), 2),
            "columns": df.columns,
        }
    )
    
    LOGGER.info("Downloaded %d records from sales_history", len(df))
    return df


@asset(
    group_name="raw_data",
    description="Download large sample from part_receipts index to Parquet file",
)
def raw_part_receipts(
    context: AssetExecutionContext, config: RawDataDownloadConfig
) -> pl.DataFrame:
    """Download large sample from part_receipts index and save to Parquet.
    
    Args:
        context: Dagster execution context.
        config: Configuration for download.
        
    Returns:
        Polars DataFrame with downloaded data.
    """
    es_config = ElasticsearchConfig(
        host=config.elasticsearch_host,
        port=config.elasticsearch_port,
        username=config.elasticsearch_username,
        password=config.elasticsearch_password,
    )
    client = ElasticsearchClient(es_config)
    
    output_dir = _ensure_output_dir(config.output_dir)
    filepath = output_dir / "part_receipts_sample.parquet"
    
    LOGGER.info(
        "Downloading up to %d documents from part_receipts index...",
        config.max_documents,
    )
    
    query: Dict[str, Any] = {"query": {"match_all": {}}}
    documents = client.scroll_index(
        index_name="part_receipts",
        query=query,
        max_documents=config.max_documents,
        scroll_size=config.scroll_size,
    )
    
    if not documents:
        LOGGER.warning("No documents found in part_receipts")
        return pl.DataFrame()
    
    df = pl.DataFrame(documents, strict=False)
    _save_to_parquet(df, filepath, "part_receipts")
    
    context.add_output_metadata(
        {
            "num_records": len(df),
            "output_file": str(filepath),
            "file_size_mb": round(filepath.stat().st_size / (1024 * 1024), 2),
            "columns": df.columns,
        }
    )
    
    LOGGER.info("Downloaded %d records from part_receipts", len(df))
    return df
