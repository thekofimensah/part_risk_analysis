"""Script to download raw data samples from Elasticsearch using Dagster assets.

Uses part-number-based sampling: ~1000 part numbers are chosen from the seed
index via alphanumeric sort, then full history for those parts is fetched from
qoh_history, sales_history, sales_backorders, and part_receipts (consistent
across indices).
"""

import glob
import os
import sys
from pathlib import Path

# Add project root to path
project_root = Path(__file__).parent.parent
sys.path.insert(0, str(project_root))

from dagster import materialize
from src.assets.raw_data_assets import (
    raw_part_number_sample,
    raw_part_receipts,
    raw_qoh_history,
    raw_sales_backorders,
    raw_sales_history,
    RawDataDownloadConfig,
)


def main() -> None:
    """Download raw data: part-number sample first, then full history per index."""
    config = RawDataDownloadConfig(
        elasticsearch_host=os.getenv(
            "ELASTICSEARCH_HOST",
            "https://my-deployment-d5837c.es.us-central1.gcp.cloud.es.io",
        ),
        elasticsearch_port=int(os.getenv("ELASTICSEARCH_PORT", "9243")),
        elasticsearch_username=os.getenv("ELK_ES_USERNAME"),
        elasticsearch_password=os.getenv("ELK_ES_PASSWORD"),
        seed_index="sales_history",
        target_part_count=1000,
        output_dir="data/raw",
        scroll_size=10000,
    )

    print("Downloading raw data (part-number sample, then full history per index):")
    print(f"  Host: {config.elasticsearch_host}")
    print(f"  Port: {config.elasticsearch_port}")
    print(f"  Seed index: {config.seed_index}")
    print(f"  Target part count: {config.target_part_count}")
    print(f"  Output directory: {config.output_dir}")
    print()

    assets = [
        raw_part_number_sample,
        raw_qoh_history,
        raw_sales_backorders,
        raw_sales_history,
        raw_part_receipts,
    ]
    cfg_dump = config.model_dump()
    run_config = {
        "ops": {
            "raw_part_number_sample": {"config": cfg_dump},
            "raw_qoh_history": {"config": cfg_dump},
            "raw_sales_backorders": {"config": cfg_dump},
            "raw_sales_history": {"config": cfg_dump},
            "raw_part_receipts": {"config": cfg_dump},
        }
    }

    results = materialize(assets, run_config=run_config)
    
    if results.success:
        print("\n✓ Successfully downloaded all raw data samples!")
        parquet_files = glob.glob("data/raw/*.parquet")
        if parquet_files:
            print("\nDownloaded files:")
            for file in sorted(parquet_files):
                size_mb = Path(file).stat().st_size / (1024 * 1024)
                print(f"  - {file} ({size_mb:.2f} MB)")
    else:
        print("\n✗ Download failed!")
        sys.exit(1)


if __name__ == "__main__":
    main()
