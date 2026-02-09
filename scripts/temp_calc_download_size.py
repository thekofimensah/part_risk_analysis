"""Temporary script: total size of downloaded raw data and optional expectation check.

Usage:
  source venv/bin/activate
  python scripts/temp_calc_download_size.py [data_dir]

Defaults to data/raw (and data/raw/batches). Reports sizes in MB/GB and, if
total_part_count.txt exists, part count for expectation context.
"""

import sys
from pathlib import Path

project_root = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(project_root))


def main() -> None:
    data_dir = Path(project_root / "data/raw")
    if len(sys.argv) > 1:
        data_dir = Path(sys.argv[1]).resolve()

    if not data_dir.exists():
        print(f"Directory does not exist: {data_dir}")
        return

    # Collect all files recursively with sizes
    files_by_ext: dict[str, list[tuple[Path, int]]] = {}
    total_bytes = 0

    for f in data_dir.rglob("*"):
        if f.is_file():
            size = f.stat().st_size
            total_bytes += size
            ext = f.suffix or "(no ext)"
            files_by_ext.setdefault(ext, []).append((f, size))

    # Also include top-level data/ files (e.g. reorder_recommendation_full.csv)
    data_root = project_root / "data"
    if data_root.exists() and data_root != data_dir:
        for f in data_root.iterdir():
            if f.is_file():
                size = f.stat().st_size
                total_bytes += size
                ext = f.suffix or "(no ext)"
                files_by_ext.setdefault(ext, []).append((f, size))

    # Report
    print("Downloaded data size summary")
    print("=" * 60)
    print(f"Root(s): {data_dir}")
    if data_root.exists() and data_root != data_dir:
        print(f"         {data_root} (top-level data/)")
    print()

    for ext in sorted(files_by_ext.keys()):
        entries = files_by_ext[ext]
        ext_total = sum(s for _, s in entries)
        print(f"  {ext:12} {len(entries):4} files  {ext_total / (1024**2):>10.2f} MB  (total)")
        for path, size in sorted(entries, key=lambda x: -x[1])[:15]:
            rel = path.relative_to(project_root) if project_root in path.parents else path
            print(f"    {rel}  {size / (1024**2):.2f} MB")
        if len(entries) > 15:
            print(f"    ... and {len(entries) - 15} more")

    print()
    total_mb = total_bytes / (1024**2)
    total_gb = total_bytes / (1024**3)
    if total_bytes >= 1024**3:
        print(f"  TOTAL: {total_mb:.2f} MB  ({total_gb:.2f} GB)")
    else:
        print(f"  TOTAL: {total_mb:.2f} MB")
    print()

    # Part count / expectation context
    total_part_file = data_dir / "batches" / "total_part_count.txt"
    if total_part_file.exists():
        try:
            n = int(total_part_file.read_text().strip())
            print(f"  Part count (from batches/total_part_count.txt): {n:,}")
            batches_1k = (n + 999) // 1000
            print(f"  Batches (if batch_size=1000): {batches_1k}")
            # Estimate expected total size from batch files if present
            batch_dir = data_dir / "batches"
            indices = ("qoh_history", "sales_backorders", "sales_history", "part_receipts")
            batch_sizes: dict[str, list[float]] = {idx: [] for idx in indices}
            if batch_dir.exists():
                for path in batch_dir.glob("*.parquet"):
                    # e.g. qoh_history_batch_0.parquet
                    name = path.stem
                    if "_batch_" in name:
                        idx = name.split("_batch_")[0]
                        if idx in batch_sizes:
                            batch_sizes[idx].append(path.stat().st_size / (1024**2))
            if any(batch_sizes[idx] for idx in indices):
                avg_mb_per_batch = sum(
                    sum(batch_sizes[idx]) / len(batch_sizes[idx]) if batch_sizes[idx] else 0
                    for idx in indices
                )
                expected_mb = avg_mb_per_batch * batches_1k
                print(f"  Expected total (from avg batch size × {batches_1k} batches): ~{expected_mb:.1f} MB")
                print(f"  Actual total: {total_mb:.2f} MB")
                if expected_mb > 0:
                    pct = (total_mb / expected_mb) * 100
                    print(f"  Progress (actual/expected): ~{pct:.1f}%")
            else:
                print("  Expectation: full download yields one *_sample.parquet per index.")
        except Exception as e:
            print(f"  (Could not read total_part_count.txt: {e})")
    else:
        print("  No total_part_count.txt found (sample run or no batched download yet).")

    # Row counts for parquet files (if any)
    try:
        import polars as pl
        parquet_files = [p for p, _ in files_by_ext.get(".parquet", [])]
        if parquet_files:
            print()
            print("  Row counts (Parquet):")
            for path in sorted(parquet_files)[:20]:
                try:
                    nrows = pl.read_parquet(path).height
                    rel = path.relative_to(project_root) if project_root in path.parents else path
                    print(f"    {rel}: {nrows:,} rows")
                except Exception as e:
                    print(f"    {path}: error {e}")
    except ImportError:
        pass


if __name__ == "__main__":
    main()
