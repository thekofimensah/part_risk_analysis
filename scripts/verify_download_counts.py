"""Verify that parquet row counts match Elasticsearch index document counts.

Usage (from repo root, with venv activated):
  python scripts/verify_download_counts.py [--parquet-dir data/raw]
"""

import argparse
import os
import sys
from pathlib import Path

project_root = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(project_root))

import polars as pl

from src.config import ElasticsearchConfig
from src.elasticsearch_client import ElasticsearchClient

INDEX_NAMES = ("qoh_history", "sales_backorders", "sales_history", "part_receipts")


def get_es_counts(client: ElasticsearchClient) -> dict[str, int]:
    """Return total document count per index from Elasticsearch."""
    counts: dict[str, int] = {}
    for index_name in INDEX_NAMES:
        try:
            resp = client.client.count(index=index_name)
            counts[index_name] = int(resp.get("count", 0))
        except Exception as e:
            counts[index_name] = -1
            print(f"  ES count failed for {index_name}: {e}", file=sys.stderr)
    return counts


def get_parquet_counts(parquet_dir: Path) -> dict[str, int]:
    """Return row count per index from *_sample.parquet files."""
    counts: dict[str, int] = {}
    for index_name in INDEX_NAMES:
        path = parquet_dir / f"{index_name}_sample.parquet"
        if not path.exists():
            counts[index_name] = -1
            continue
        try:
            df = pl.read_parquet(path)
            counts[index_name] = len(df)
        except Exception as e:
            counts[index_name] = -1
            print(f"  Parquet read failed for {path}: {e}", file=sys.stderr)
    return counts


def main() -> int:
    parser = argparse.ArgumentParser(description="Compare ES index counts to parquet row counts.")
    parser.add_argument(
        "--parquet-dir",
        type=str,
        default="data/raw",
        help="Directory containing *_sample.parquet files (default: data/raw).",
    )
    args = parser.parse_args()
    parquet_dir = Path(args.parquet_dir)
    if not parquet_dir.is_dir():
        print(f"Error: {parquet_dir} is not a directory.", file=sys.stderr)
        return 1

    config = ElasticsearchConfig(
        host=os.getenv("ELASTICSEARCH_HOST", "https://my-deployment-d5837c.es.us-central1.gcp.cloud.es.io"),
        port=int(os.getenv("ELASTICSEARCH_PORT", "9243")),
        username=os.getenv("ELK_ES_USERNAME"),
        password=os.getenv("ELK_ES_PASSWORD"),
    )
    client = ElasticsearchClient(config)

    print("Fetching Elasticsearch index counts...")
    es_counts = get_es_counts(client)
    print("Reading parquet row counts...")
    pq_counts = get_parquet_counts(parquet_dir)

    print()
    print("Index               | ES (total docs) | Parquet (rows) | Match")
    print("-" * 65)
    all_match = True
    for index_name in INDEX_NAMES:
        es_n = es_counts.get(index_name, -1)
        pq_n = pq_counts.get(index_name, -1)
        if es_n < 0 or pq_n < 0:
            match = "?"
            all_match = False
        else:
            match = "yes" if es_n == pq_n else "no"
            if es_n != pq_n:
                all_match = False
        print(f"{index_name:20} | {es_n:>15,} | {pq_n:>14,} | {match}")
    print("-" * 65)
    if all_match:
        print("All counts match.")
        return 0
    print()
    print("Note: Download is part-number-based from sales_history. Parquet contains only")
    print("documents whose PartNumber appears in sales_history; ES totals include all docs")
    print("in the index. So Parquet <= ES is expected. sales_history match = full coverage")
    print("for that index.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
