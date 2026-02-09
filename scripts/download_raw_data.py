"""Script to download raw data from Elasticsearch using Dagster assets.

Two modes:
- Sample (default): ~1000 part numbers from the seed index (alphanumeric sort),
  then full history for those parts from qoh_history, sales_history,
  sales_backorders, part_receipts (consistent across indices).
- Full in batches: all part numbers, fetched in batches of N (e.g. 1000) at a
  time. Each batch writes to data/raw/batches/{index}_batch_{i}.parquet; at the
  end batches are concatenated into {index}_sample.parquet.
"""

import argparse
import glob
import math
import os
import sys
import time
from pathlib import Path

# Add project root to path
project_root = Path(__file__).parent.parent
sys.path.insert(0, str(project_root))

import polars as pl
from dagster import materialize

from src.assets.raw_data_assets import (
    raw_part_number_sample,
    raw_part_receipts,
    raw_qoh_history,
    raw_sales_backorders,
    raw_sales_history,
    RawDataDownloadConfig,
)

INDEX_NAMES = ("qoh_history", "sales_backorders", "sales_history", "part_receipts")


def _build_config(
    batch_index: int | None = None,
    batch_size: int = 1000,
    output_dir: str = "data/raw",
    full_index_dump: bool = False,
) -> RawDataDownloadConfig:
    return RawDataDownloadConfig(
        elasticsearch_host=os.getenv(
            "ELASTICSEARCH_HOST",
            "https://my-deployment-d5837c.es.us-central1.gcp.cloud.es.io",
        ),
        elasticsearch_port=int(os.getenv("ELASTICSEARCH_PORT", "9243")),
        elasticsearch_username=os.getenv("ELK_ES_USERNAME"),
        elasticsearch_password=os.getenv("ELK_ES_PASSWORD"),
        seed_index="sales_history",
        target_part_count=1000,
        output_dir=output_dir,
        scroll_size=10000,
        batch_index=batch_index,
        batch_size=batch_size,
        full_index_dump=full_index_dump,
    )


def _run_one_batch(
    batch_index: int,
    batch_size: int,
    output_dir: Path,
    assets: list,
    max_retries: int = 3,
    retry_delay_sec: float = 30.0,
) -> bool:
    """Materialize all assets for a single batch. Retries on failure. Returns True on success."""
    for attempt in range(max_retries):
        try:
            config = _build_config(
                batch_index=batch_index,
                batch_size=batch_size,
                output_dir=str(output_dir),
            )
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
            result = materialize(assets, run_config=run_config)
            if result.success:
                return True
        except Exception as e:
            print(f"  Batch {batch_index} attempt {attempt + 1}/{max_retries} failed: {e}")
        if attempt < max_retries - 1:
            print(f"  Retrying in {retry_delay_sec:.0f}s...")
            time.sleep(retry_delay_sec)
    return False


def _concat_batches(output_dir: Path, keep_batches: bool) -> None:
    """Concatenate batch Parquet files into final *_sample.parquet and optionally remove batches."""
    batches_dir = output_dir / "batches"
    if not batches_dir.exists():
        return
    for index_name in INDEX_NAMES:
        pattern = batches_dir / f"{index_name}_batch_*.parquet"
        files = sorted(glob.glob(str(pattern)), key=lambda p: int(Path(p).stem.split("_")[-1]))
        if not files:
            continue
        dfs = [pl.read_parquet(f) for f in files]
        # Drop fully empty frames so concat schema is defined; batches can have type mismatches (Int64 vs String)
        non_empty = [df for df in dfs if df.height > 0 or df.width > 0]
        if not non_empty:
            combined = pl.DataFrame()
        else:
            try:
                combined = pl.concat(non_empty, how="vertical_relaxed")
            except Exception:
                # Fallback if vertical_relaxed still hits schema issues (e.g. very old Polars)
                combined = pl.concat(non_empty, how="diagonal_relaxed")
        out_path = output_dir / f"{index_name}_sample.parquet"
        combined.write_parquet(out_path, compression="snappy")
        size_mb = out_path.stat().st_size / (1024 * 1024)
        print(f"  Concatenated {len(files)} batches -> {out_path} ({len(combined):,} rows, {size_mb:.2f} MB)")
    if not keep_batches:
        for f in batches_dir.glob("*.parquet"):
            f.unlink()
        for name in ("total_part_count.txt", "batch_size.txt"):
            f = batches_dir / name
            if f.exists():
                f.unlink()
        try:
            batches_dir.rmdir()
        except OSError:
            pass


def run_sample_mode(output_dir: Path) -> bool:
    """Single run: first target_part_count part numbers, one file per index."""
    config = _build_config(output_dir=str(output_dir))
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
    result = materialize(assets, run_config=run_config)
    return result.success


def _next_missing_batch(output_dir: Path, num_batches: int) -> int | None:
    """First batch index (0..num_batches-1) for which any index file is missing. None if all present."""
    batches_dir = output_dir / "batches"
    if not batches_dir.exists():
        return 0
    for i in range(num_batches):
        for index_name in INDEX_NAMES:
            if not (batches_dir / f"{index_name}_batch_{i}.parquet").exists():
                return i
    return None


def _read_batch_meta(output_dir: Path) -> tuple[int, int | None] | None:
    """Read (total_part_count, batch_size) from batches dir. None if total file missing."""
    total_file = output_dir / "batches" / "total_part_count.txt"
    batch_size_file = output_dir / "batches" / "batch_size.txt"
    if not total_file.exists():
        return None
    total_part_count = int(total_file.read_text(encoding="utf-8").strip())
    batch_size = (
        int(batch_size_file.read_text(encoding="utf-8").strip())
        if batch_size_file.exists()
        else None
    )
    return (total_part_count, batch_size)


def run_all_batched(
    batch_size: int,
    output_dir: Path,
    keep_batches: bool,
    start_batch: int = 0,
    auto_resume: bool = False,
    max_retries: int = 3,
    retry_delay_sec: float = 30.0,
) -> bool:
    """Download all part numbers in batches of batch_size, then concat to final files.

    If start_batch > 0 (or auto_resume finds missing batches), runs only missing batches.
    On resume, batch_size is read from batches/batch_size.txt (written at batch 0) so
    boundaries stay consistent; CLI --batch-size is ignored for resume.
    """
    total_file = output_dir / "batches" / "total_part_count.txt"
    batch_size_file = output_dir / "batches" / "batch_size.txt"
    assets = [
        raw_part_number_sample,
        raw_qoh_history,
        raw_sales_backorders,
        raw_sales_history,
        raw_part_receipts,
    ]

    if start_batch > 0:
        if not total_file.exists():
            print(f"\n✗ Resume requires {total_file} (run batch 0 first).")
            return False
        meta = _read_batch_meta(output_dir)
        if meta is None or meta[1] is None:
            print("\n✗ Resume requires batches/batch_size.txt (run batch 0 first with this script version).")
            return False
        total_part_count, resumed_batch_size = meta[0], meta[1]
        batch_size = resumed_batch_size
        num_batches = math.ceil(total_part_count / batch_size)
        print(f"Resuming from batch {start_batch} (total parts: {total_part_count}, batch_size: {batch_size}, batches: {num_batches})")
    elif auto_resume and total_file.exists():
        meta = _read_batch_meta(output_dir)
        total_part_count = meta[0] if meta is not None else int(total_file.read_text(encoding="utf-8").strip())
        if meta is not None and meta[1] is not None:
            batch_size = meta[1]
        num_batches = math.ceil(total_part_count / batch_size)
        next_batch = _next_missing_batch(output_dir, num_batches)
        if next_batch is None:
            print(f"All {num_batches} batches already present. Concatenating...")
            _concat_batches(output_dir, keep_batches)
            return True
        start_batch = next_batch
        print(f"Auto-resume: total parts {total_part_count}, batches {num_batches}, next missing: {start_batch}")
    else:
        config = _build_config(batch_index=0, batch_size=batch_size, output_dir=str(output_dir))
        print("Downloading all raw data in batches:")
        print(f"  Host: {config.elasticsearch_host}")
        print(f"  Port: {config.elasticsearch_port}")
        print(f"  Seed index: {config.seed_index}")
        print(f"  Batch size: {batch_size}")
        print(f"  Output directory: {config.output_dir}")
        print()
        if not _run_one_batch(0, batch_size, output_dir, assets, max_retries, retry_delay_sec):
            return False
        if not total_file.exists():
            print("\n✗ total_part_count.txt not found after batch 0")
            return False
        total_part_count = int(total_file.read_text(encoding="utf-8").strip())
        num_batches = math.ceil(total_part_count / batch_size)
        batch_size_file.write_text(str(batch_size), encoding="utf-8")
        print(f"\nTotal part numbers: {total_part_count}; batches: {num_batches}")
        start_batch = 1

    for i in range(start_batch, num_batches):
        print(f"\n--- Batch {i + 1}/{num_batches} ---")
        if not _run_one_batch(i, batch_size, output_dir, assets, max_retries, retry_delay_sec):
            return False
    print("\nConcatenating batches into final files...")
    _concat_batches(output_dir, keep_batches)
    return True


def run_full_dump(
    output_dir: Path,
    keep_batches: bool,
    max_retries: int = 3,
    retry_delay_sec: float = 30.0,
) -> bool:
    """Download every document from each index (no part-number filter), then concat."""
    assets = [
        raw_part_number_sample,
        raw_qoh_history,
        raw_sales_backorders,
        raw_sales_history,
        raw_part_receipts,
    ]
    config = _build_config(output_dir=str(output_dir), full_index_dump=True)
    print("Full index dump: downloading all documents from each index (no part filter).")
    print(f"  Host: {config.elasticsearch_host}")
    print(f"  Output directory: {config.output_dir}")
    print()
    for attempt in range(max_retries):
        try:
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
            result = materialize(assets, run_config=run_config)
            if result.success:
                print("\nConcatenating batches into final files...")
                _concat_batches(output_dir, keep_batches)
                return True
        except Exception as e:
            print(f"  Attempt {attempt + 1}/{max_retries} failed: {e}")
        if attempt < max_retries - 1:
            print(f"  Retrying in {retry_delay_sec:.0f}s...")
            time.sleep(retry_delay_sec)
    return False


def run_concat_only(output_dir: Path, keep_batches: bool) -> bool:
    """Only concatenate existing batch files into *_sample.parquet (no download)."""
    batches_dir = output_dir / "batches"
    if not batches_dir.exists():
        print(f"\n✗ No batches directory at {batches_dir}")
        return False
    total_file = batches_dir / "total_part_count.txt"
    if not total_file.exists():
        print("(No total_part_count.txt; concatenating whatever batch files exist.)")
    print("Concatenating existing batch files into final *_sample.parquet...")
    _concat_batches(output_dir, keep_batches)
    return True


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Download raw data from Elasticsearch (sample or all data in batches)."
    )
    parser.add_argument(
        "--all-batched",
        action="store_true",
        help="Download all part numbers in batches instead of a fixed sample.",
    )
    parser.add_argument(
        "--batch-size",
        type=int,
        default=1000,
        metavar="N",
        help="Part numbers per batch when using --all-batched (default: 1000).",
    )
    parser.add_argument(
        "--keep-batches",
        action="store_true",
        help="Keep batch Parquet files under data/raw/batches/ after concatenation.",
    )
    parser.add_argument(
        "--output-dir",
        type=str,
        default="data/raw",
        help="Output directory for Parquet files (default: data/raw).",
    )
    parser.add_argument(
        "--start-batch",
        type=int,
        default=0,
        metavar="N",
        help="Start from batch N (resume). Requires batches/ and total_part_count.txt from a previous run.",
    )
    parser.add_argument(
        "--auto-resume",
        action="store_true",
        help="With --all-batched: detect first missing batch and resume from there (ignores --start-batch if batches exist).",
    )
    parser.add_argument(
        "--concat-only",
        action="store_true",
        help="Only merge existing batch Parquet files into *_sample.parquet (no download). Use after all batches are on disk.",
    )
    parser.add_argument(
        "--full-dump",
        action="store_true",
        dest="full_dump",
        help="Download every document from each index (no part-number filter).",
    )
    parser.add_argument(
        "--retries",
        type=int,
        default=3,
        metavar="N",
        help="Max retries per batch on failure (default: 3).",
    )
    parser.add_argument(
        "--retry-delay",
        type=float,
        default=30.0,
        metavar="SEC",
        help="Seconds to wait between retries (default: 30).",
    )
    args = parser.parse_args()
    output_dir = Path(args.output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    if args.concat_only:
        success = run_concat_only(output_dir, args.keep_batches)
    elif args.full_dump:
        success = run_full_dump(
            output_dir,
            args.keep_batches,
            max_retries=args.retries,
            retry_delay_sec=args.retry_delay,
        )
    elif args.all_batched:
        success = run_all_batched(
            args.batch_size,
            output_dir,
            args.keep_batches,
            start_batch=args.start_batch,
            auto_resume=args.auto_resume,
            max_retries=args.retries,
            retry_delay_sec=args.retry_delay,
        )
    else:
        success = run_sample_mode(output_dir)

    if success:
        print("\n✓ Download finished successfully.")
        parquet_files = list(output_dir.glob("*.parquet"))
        if parquet_files:
            print("\nFinal files:")
            for f in sorted(parquet_files):
                size_mb = f.stat().st_size / (1024 * 1024)
                print(f"  - {f} ({size_mb:.2f} MB)")
        return 0
    print("\n✗ Download failed!")
    return 1


if __name__ == "__main__":
    sys.exit(main())
