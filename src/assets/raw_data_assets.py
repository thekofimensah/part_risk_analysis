"""Dagster assets for downloading raw data samples from Elasticsearch to Parquet files.

Sampling is part-number based: a fixed set of ~1000 part numbers is chosen via
alphanumeric sort on a seed index, then all documents for those parts are
fetched from each index (full history per part). This keeps the sample
consistent across qoh_history, sales_history, sales_backorders, and part_receipts.
"""

import logging
from pathlib import Path
from typing import Any, Dict, List

import polars as pl
from dagster import AssetExecutionContext, asset

from src.assets.config import ElasticsearchAssetConfig
from src.config import ElasticsearchConfig, LOGGER
from src.elasticsearch_client import ElasticsearchClient

LOGGER = logging.getLogger(__name__)

PART_NUMBER_SAMPLE_FILENAME = "part_number_sample.parquet"
PART_NUMBER_FIELD = "PartNumber.keyword"
SCROLL_SAFETY_CAP = 50_000_000  # ceiling when fetching by part numbers (full history)


class RawDataDownloadConfig(ElasticsearchAssetConfig):
    """Configuration for raw data download assets.

    Uses part-number-based sampling: distinct part numbers from seed_index are
    sorted alphanumerically and the first target_part_count are taken as the
    delimiter set. All documents for those parts are then fetched from each
    index (full history), giving a consistent subset across indices.
    """

    seed_index: str = "sales_history"
    target_part_count: int = 1000
    output_dir: str = "data/raw"
    scroll_size: int = 10000  # max allowed by Elasticsearch
    part_number_field: str = PART_NUMBER_FIELD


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


def _load_part_number_list(output_dir: str) -> List[str]:
    """Load the chosen part-number list from the part-number sample Parquet.

    Call only after raw_part_number_sample has been materialized.

    Args:
        output_dir: Directory containing part_number_sample.parquet.

    Returns:
        List of part number strings.

    Raises:
        FileNotFoundError: If part_number_sample.parquet is missing.
    """
    path = Path(output_dir) / PART_NUMBER_SAMPLE_FILENAME
    if not path.exists():
        raise FileNotFoundError(
            f"Part number sample not found at {path}. "
            "Materialize raw_part_number_sample first."
        )
    df = pl.read_parquet(path)
    if "PartNumber" not in df.columns:
        raise ValueError(
            f"Part number sample at {path} must have column 'PartNumber'"
        )
    return df["PartNumber"].to_list()


@asset(
    group_name="raw_data",
    description="Compute part-number sample (alphanumeric sort, first N) and write to Parquet",
)
def raw_part_number_sample(
    context: AssetExecutionContext, config: RawDataDownloadConfig
) -> pl.DataFrame:
    """Build the part-number sample used by all raw_* index assets.

    Fetches distinct PartNumber from the seed index via terms aggregation,
    sorts them alphanumerically, and takes the first target_part_count as the
    delimiter set. Writes that list to output_dir/part_number_sample.parquet
    so downstream raw_* assets can fetch full history for those parts only.
    """
    es_config = ElasticsearchConfig(
        host=config.elasticsearch_host,
        port=config.elasticsearch_port,
        username=config.elasticsearch_username,
        password=config.elasticsearch_password,
    )
    client = ElasticsearchClient(es_config)
    output_dir = _ensure_output_dir(config.output_dir)
    filepath = output_dir / PART_NUMBER_SAMPLE_FILENAME

    all_parts = client.get_distinct_part_numbers(
        index_name=config.seed_index,
        part_number_field=config.part_number_field,
    )
    selected = sorted(all_parts)[: config.target_part_count]
    if not selected:
        LOGGER.warning(
            "No part numbers from %s; writing empty part-number sample",
            config.seed_index,
        )
    df = pl.DataFrame({"PartNumber": selected})
    df.write_parquet(filepath, compression="snappy")
    LOGGER.info(
        "Wrote %d part numbers to %s (seed=%s, target=%d)",
        len(selected),
        filepath,
        config.seed_index,
        config.target_part_count,
    )
    context.add_output_metadata(
        {
            "num_part_numbers": len(selected),
            "output_file": str(filepath),
            "seed_index": config.seed_index,
            "target_part_count": config.target_part_count,
        }
    )
    return df


def _scroll_by_part_numbers(
    client: ElasticsearchClient,
    index_name: str,
    part_numbers: List[str],
    part_number_field: str,
    scroll_size: int,
) -> List[Dict[str, Any]]:
    """Scroll an index for all documents whose part number is in the given list."""
    if not part_numbers:
        return []
    query: Dict[str, Any] = {
        "query": {"terms": {part_number_field: part_numbers}}
    }
    return client.scroll_index(
        index_name=index_name,
        query=query,
        max_documents=SCROLL_SAFETY_CAP,
        scroll_size=scroll_size,
    )


@asset(
    group_name="raw_data",
    description="Download full history for part-number sample from qoh_history index",
    deps=[raw_part_number_sample],
)
def raw_qoh_history(
    context: AssetExecutionContext, config: RawDataDownloadConfig
) -> pl.DataFrame:
    """Download full history for the part-number sample from qoh_history.

    Uses the part list from raw_part_number_sample (same ~1000 parts across
    indices) and fetches every document for those parts.
    """
    part_numbers = _load_part_number_list(config.output_dir)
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
        "Downloading full history for %d part numbers from qoh_history...",
        len(part_numbers),
    )
    documents = _scroll_by_part_numbers(
        client,
        "qoh_history",
        part_numbers,
        config.part_number_field,
        config.scroll_size,
    )
    if not documents:
        LOGGER.warning("No documents found in qoh_history for part-number sample")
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
    description="Download full history for part-number sample from sales_backorders index",
    deps=[raw_part_number_sample],
)
def raw_sales_backorders(
    context: AssetExecutionContext, config: RawDataDownloadConfig
) -> pl.DataFrame:
    """Download full history for the part-number sample from sales_backorders."""
    part_numbers = _load_part_number_list(config.output_dir)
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
        "Downloading full history for %d part numbers from sales_backorders...",
        len(part_numbers),
    )
    documents = _scroll_by_part_numbers(
        client,
        "sales_backorders",
        part_numbers,
        config.part_number_field,
        config.scroll_size,
    )
    if not documents:
        LOGGER.warning(
            "No documents found in sales_backorders for part-number sample"
        )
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
    description="Download full history for part-number sample from sales_history index",
    deps=[raw_part_number_sample],
)
def raw_sales_history(
    context: AssetExecutionContext, config: RawDataDownloadConfig
) -> pl.DataFrame:
    """Download full history for the part-number sample from sales_history."""
    part_numbers = _load_part_number_list(config.output_dir)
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
        "Downloading full history for %d part numbers from sales_history...",
        len(part_numbers),
    )
    documents = _scroll_by_part_numbers(
        client,
        "sales_history",
        part_numbers,
        config.part_number_field,
        config.scroll_size,
    )
    if not documents:
        LOGGER.warning(
            "No documents found in sales_history for part-number sample"
        )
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
    description="Download full history for part-number sample from part_receipts index",
    deps=[raw_part_number_sample],
)
def raw_part_receipts(
    context: AssetExecutionContext, config: RawDataDownloadConfig
) -> pl.DataFrame:
    """Download full history for the part-number sample from part_receipts."""
    part_numbers = _load_part_number_list(config.output_dir)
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
        "Downloading full history for %d part numbers from part_receipts...",
        len(part_numbers),
    )
    documents = _scroll_by_part_numbers(
        client,
        "part_receipts",
        part_numbers,
        config.part_number_field,
        config.scroll_size,
    )
    if not documents:
        LOGGER.warning(
            "No documents found in part_receipts for part-number sample"
        )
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
