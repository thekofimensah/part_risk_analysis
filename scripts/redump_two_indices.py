"""Re-dump only sales_backorders and part_receipts (full index), then concat all batches."""
import importlib.util
import sys
from pathlib import Path

project_root = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(project_root))

from dagster import materialize

from src.assets.raw_data_assets import (
    raw_part_number_sample,
    raw_part_receipts,
    raw_sales_backorders,
)

# Load download_raw_data module from scripts/
spec = importlib.util.spec_from_file_location(
    "download_raw_data", project_root / "scripts" / "download_raw_data.py"
)
assert spec and spec.loader
download_raw_data = importlib.util.module_from_spec(spec)
spec.loader.exec_module(download_raw_data)
_build_config = download_raw_data._build_config
_concat_batches = download_raw_data._concat_batches

def main() -> int:
    output_dir = Path("data/raw")
    config = _build_config(output_dir=str(output_dir), full_index_dump=True)
    cfg_dump = config.model_dump()
    assets = [raw_part_number_sample, raw_sales_backorders, raw_part_receipts]
    run_config = {
        "ops": {
            "raw_part_number_sample": {"config": cfg_dump},
            "raw_sales_backorders": {"config": cfg_dump},
            "raw_part_receipts": {"config": cfg_dump},
        }
    }
    print("Re-dumping sales_backorders and part_receipts (full index)...")
    result = materialize(assets, run_config=run_config)
    if not result.success:
        print("Materialize failed.", file=sys.stderr)
        return 1
    print("Concatenating all batch files...")
    _concat_batches(output_dir, keep_batches=True)
    return 0

if __name__ == "__main__":
    sys.exit(main())
