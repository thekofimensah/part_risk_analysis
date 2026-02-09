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

    For full download in batches: set batch_index (0-based) and batch_size.
    raw_part_number_sample will fetch all part numbers, sort, and take the
    slice [batch_index * batch_size : (batch_index + 1) * batch_size].
    Index assets write to output_dir/batches/{index}_batch_{batch_index}.parquet.
    """

    seed_index: str = "sales_history"
    target_part_count: int = 1000
    output_dir: str = "data/raw"
    scroll_size: int = 10000  # max allowed by Elasticsearch
    part_number_field: str = PART_NUMBER_FIELD
    # Full download in batches: batch_index 0-based, batch_size parts per batch
    batch_index: int | None = None
    batch_size: int = 1000
    # Full index dump: scroll each index entirely (match_all), no part-number filter
    full_index_dump: bool = False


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


def _index_output_path(
    output_dir: Path, index_name: str, config: RawDataDownloadConfig
) -> Path:
    """Path for index Parquet: batches subdir when batch_index is set, else sample file."""
    if config.batch_index is not None:
        batches_dir = output_dir / "batches"
        batches_dir.mkdir(parents=True, exist_ok=True)
        return batches_dir / f"{index_name}_batch_{config.batch_index}.parquet"
    return output_dir / f"{index_name}_sample.parquet"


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
    sorts them alphanumerically. Then either:
    - If batch_index is set: takes slice [batch_index * batch_size : (batch_index + 1) * batch_size]
      and adds metadata total_part_count for the script to know number of batches.
    - Else: takes the first target_part_count as the delimiter set.
    Writes that list to output_dir/part_number_sample.parquet so downstream
    raw_* assets can fetch full history for those parts only.
    """
    if config.full_index_dump:
        output_dir = _ensure_output_dir(config.output_dir)
        filepath = output_dir / PART_NUMBER_SAMPLE_FILENAME
        pl.DataFrame({"PartNumber": []}).write_parquet(filepath, compression="snappy")
        context.add_output_metadata({"num_part_numbers": 0, "full_index_dump": True})
        return pl.DataFrame({"PartNumber": []})

    es_config = ElasticsearchConfig(
        host=config.elasticsearch_host,
        port=config.elasticsearch_port,
        username=config.elasticsearch_username,
        password=config.elasticsearch_password,
    )
    client = ElasticsearchClient(es_config)
    output_dir = _ensure_output_dir(config.output_dir)
    filepath = output_dir / PART_NUMBER_SAMPLE_FILENAME

    if config.batch_index is not None:
        # Full download: use composite aggregation to get all part numbers (no terms limit)
        sorted_parts = client.get_all_distinct_part_numbers(
            index_name=config.seed_index,
            part_number_field=config.part_number_field,
        )
    else:
        all_parts = client.get_distinct_part_numbers(
            index_name=config.seed_index,
            part_number_field=config.part_number_field,
        )
        sorted_parts = sorted(all_parts)

    if config.batch_index is not None:
        start = config.batch_index * config.batch_size
        end = start + config.batch_size
        selected = sorted_parts[start:end]
        total_part_count = len(sorted_parts)
        (output_dir / "batches").mkdir(parents=True, exist_ok=True)
        (output_dir / "batches" / "total_part_count.txt").write_text(
            str(total_part_count), encoding="utf-8"
        )
        LOGGER.info(
            "Batch %d: selected part numbers [%d:%d] of %d (batch_size=%d)",
            config.batch_index,
            start,
            end,
            total_part_count,
            config.batch_size,
        )
        context.add_output_metadata(
            {
                "num_part_numbers": len(selected),
                "total_part_count": total_part_count,
                "batch_index": config.batch_index,
                "batch_size": config.batch_size,
                "output_file": str(filepath),
                "seed_index": config.seed_index,
            }
        )
    else:
        selected = sorted_parts[: config.target_part_count]
        if not selected:
            LOGGER.warning(
                "No part numbers from %s; writing empty part-number sample",
                config.seed_index,
            )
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

    df = pl.DataFrame({"PartNumber": selected})
    df.write_parquet(filepath, compression="snappy")
    return df


def _documents_to_dataframe(documents: List[Dict[str, Any]]) -> pl.DataFrame:
    """Build a Polars DataFrame from ES hit dicts. Handles inconsistent struct/nested types.

    ES documents can have the same struct field names but different inner types across rows
    (e.g. LocationDetails, PurchaseOrderDetails), which makes pl.DataFrame(documents)
    raise (including Rust PanicException). We try direct construction first; on failure
    we fall back to row-by-row concat with vertical_relaxed so Polars coerces types.
    """
    if not documents:
        return pl.DataFrame()
    try:
        return pl.DataFrame(documents, strict=False)
    except BaseException:
        pass
    # Fallback: chunked or row-by-row, then concat with type coercion (slower but robust)
    chunk_size = 500
    chunks: List[pl.DataFrame] = []
    for i in range(0, len(documents), chunk_size):
        chunk_docs = documents[i : i + chunk_size]
        try:
            chunks.append(pl.DataFrame(chunk_docs, strict=False))
        except BaseException:
            for doc in chunk_docs:
                try:
                    chunks.append(pl.DataFrame([doc], strict=False))
                except BaseException:
                    chunks.append(
                        pl.DataFrame([{k: str(v) for k, v in doc.items()}], strict=False)
                    )
    if not chunks:
        return pl.DataFrame()
    return pl.concat(chunks, how="vertical_relaxed")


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


def _full_dump_index_to_batches(
    client: ElasticsearchClient,
    index_name: str,
    output_dir: Path,
    scroll_size: int,
    batch_write_size: int = 50000,
) -> int:
    """Scroll entire index (match_all) and write batch parquet files. Returns total rows."""
    batches_dir = output_dir / "batches"
    batches_dir.mkdir(parents=True, exist_ok=True)
    query: Dict[str, Any] = {"query": {"match_all": {}}}
    total_rows = 0
    for batch_index, documents in enumerate(
        client.scroll_index_yield_batches(
            index_name=index_name,
            query=query,
            scroll_size=scroll_size,
            batch_size=batch_write_size,
        )
    ):
        if not documents:
            continue
        df = _documents_to_dataframe(documents)
        filepath = batches_dir / f"{index_name}_batch_{batch_index}.parquet"
        _save_to_parquet(df, filepath, index_name)
        total_rows += len(df)
    return total_rows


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
    When full_index_dump: scrolls entire index (match_all) and writes batch parquets.
    """
    es_config = ElasticsearchConfig(
        host=config.elasticsearch_host,
        port=config.elasticsearch_port,
        username=config.elasticsearch_username,
        password=config.elasticsearch_password,
    )
    client = ElasticsearchClient(es_config)
    output_dir = _ensure_output_dir(config.output_dir)

    if config.full_index_dump:
        LOGGER.info("Full dump: scrolling entire qoh_history index...")
        total_rows = _full_dump_index_to_batches(
            client, "qoh_history", output_dir, config.scroll_size
        )
        context.add_output_metadata(
            {"num_records": total_rows, "output": "batches", "full_index_dump": True}
        )
        return pl.DataFrame({"index": ["qoh_history"], "rows": [total_rows]})

    part_numbers = _load_part_number_list(config.output_dir)
    filepath = _index_output_path(output_dir, "qoh_history", config)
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
    df = _documents_to_dataframe(documents)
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
    es_config = ElasticsearchConfig(
        host=config.elasticsearch_host,
        port=config.elasticsearch_port,
        username=config.elasticsearch_username,
        password=config.elasticsearch_password,
    )
    client = ElasticsearchClient(es_config)
    output_dir = _ensure_output_dir(config.output_dir)
    if config.full_index_dump:
        LOGGER.info("Full dump: scrolling entire sales_backorders index...")
        total_rows = _full_dump_index_to_batches(
            client, "sales_backorders", output_dir, config.scroll_size
        )
        context.add_output_metadata(
            {"num_records": total_rows, "output": "batches", "full_index_dump": True}
        )
        return pl.DataFrame({"index": ["sales_backorders"], "rows": [total_rows]})
    part_numbers = _load_part_number_list(config.output_dir)
    filepath = _index_output_path(output_dir, "sales_backorders", config)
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
    df = _documents_to_dataframe(documents)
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
    es_config = ElasticsearchConfig(
        host=config.elasticsearch_host,
        port=config.elasticsearch_port,
        username=config.elasticsearch_username,
        password=config.elasticsearch_password,
    )
    client = ElasticsearchClient(es_config)
    output_dir = _ensure_output_dir(config.output_dir)
    if config.full_index_dump:
        LOGGER.info("Full dump: scrolling entire sales_history index...")
        total_rows = _full_dump_index_to_batches(
            client, "sales_history", output_dir, config.scroll_size
        )
        context.add_output_metadata(
            {"num_records": total_rows, "output": "batches", "full_index_dump": True}
        )
        return pl.DataFrame({"index": ["sales_history"], "rows": [total_rows]})
    part_numbers = _load_part_number_list(config.output_dir)
    filepath = _index_output_path(output_dir, "sales_history", config)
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
    df = _documents_to_dataframe(documents)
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
    es_config = ElasticsearchConfig(
        host=config.elasticsearch_host,
        port=config.elasticsearch_port,
        username=config.elasticsearch_username,
        password=config.elasticsearch_password,
    )
    client = ElasticsearchClient(es_config)
    output_dir = _ensure_output_dir(config.output_dir)
    if config.full_index_dump:
        LOGGER.info("Full dump: scrolling entire part_receipts index...")
        total_rows = _full_dump_index_to_batches(
            client, "part_receipts", output_dir, config.scroll_size
        )
        context.add_output_metadata(
            {"num_records": total_rows, "output": "batches", "full_index_dump": True}
        )
        return pl.DataFrame({"index": ["part_receipts"], "rows": [total_rows]})
    part_numbers = _load_part_number_list(config.output_dir)
    filepath = _index_output_path(output_dir, "part_receipts", config)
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
    df = _documents_to_dataframe(documents)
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
