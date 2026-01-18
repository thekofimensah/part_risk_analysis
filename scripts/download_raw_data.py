"""Script to download raw data samples from Elasticsearch using Dagster assets."""

import os
import sys
from pathlib import Path

# Add project root to path
project_root = Path(__file__).parent.parent
sys.path.insert(0, str(project_root))

from dagster import build_op_context, materialize
from src.assets.raw_data_assets import (
    raw_part_receipts,
    raw_qoh_history,
    raw_sales_backorders,
    raw_sales_history,
    RawDataDownloadConfig,
)


def main():
    """Download raw data samples from all major indices."""
    # Get configuration from environment variables
    config = RawDataDownloadConfig(
        elasticsearch_host=os.getenv(
            "ELASTICSEARCH_HOST", "https://my-deployment-d5837c.es.us-central1.gcp.cloud.es.io"
        ),
        elasticsearch_port=int(os.getenv("ELASTICSEARCH_PORT", "9243")),
        elasticsearch_username=os.getenv("ELK_ES_USERNAME"),
        elasticsearch_password=os.getenv("ELK_ES_PASSWORD"),
        max_documents=1_000_000,  # Very high limit to download all data
        output_dir="data/raw",
        scroll_size=10000,  # max allowed by Elasticsearch
    )
    
    print(f"Downloading raw data samples with config:")
    print(f"  Host: {config.elasticsearch_host}")
    print(f"  Port: {config.elasticsearch_port}")
    print(f"  Max documents per index: {config.max_documents}")
    print(f"  Output directory: {config.output_dir}")
    print()
    
    # Materialize all assets with config
    assets = [
        raw_qoh_history,
        raw_sales_backorders,
        raw_sales_history,
        raw_part_receipts,
    ]
    
    # Pass config via run_config
    run_config = {
        "ops": {
            "raw_qoh_history": {"config": config.model_dump()},
            "raw_sales_backorders": {"config": config.model_dump()},
            "raw_sales_history": {"config": config.model_dump()},
            "raw_part_receipts": {"config": config.model_dump()},
        }
    }
    
    results = materialize(assets, run_config=run_config)
    
    if results.success:
        print("\n✓ Successfully downloaded all raw data samples!")
        # List downloaded files
        import glob
        from pathlib import Path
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
