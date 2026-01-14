"""Data exploration utilities for raw Parquet files."""

import logging
from pathlib import Path
from typing import Any

import polars as pl

LOGGER = logging.getLogger(__name__)


def load_raw_data(index_name: str, data_dir: str | Path | None = None) -> pl.DataFrame:
    """Load raw data sample from Parquet file.
    
    Args:
        index_name: Name of the index (e.g., "qoh_history", "sales_backorders").
        data_dir: Directory containing raw data files. If None, tries to find project root.
                  Defaults to "data/raw" relative to project root.
        
    Returns:
        Polars DataFrame with the loaded data.
        
    Raises:
        FileNotFoundError: If the Parquet file doesn't exist.
    """
    if data_dir is None:
        # Try to find project root by looking for src/ directory
        current = Path.cwd()
        # Check current directory and parents
        for path in [current, current.parent, current.parent.parent]:
            if (path / "src" / "exploration.py").exists():
                data_dir = path / "data" / "raw"
                break
        else:
            # Fallback to relative path
            data_dir = Path("data/raw")
    else:
        data_dir = Path(data_dir)
    
    filepath = data_dir / f"{index_name}_sample.parquet"
    
    if not filepath.exists():
        # Try absolute path resolution
        abs_path = filepath.resolve()
        if not abs_path.exists():
            raise FileNotFoundError(
                f"Raw data file not found: {filepath}\n"
                f"  Tried: {filepath}\n"
                f"  Absolute: {abs_path}\n"
                f"  Current dir: {Path.cwd()}\n"
                f"  Data dir: {data_dir}"
            )
        filepath = abs_path
    
    df = pl.read_parquet(filepath)
    LOGGER.info("Loaded %d records from %s", len(df), filepath)
    return df


def get_basic_stats(df: pl.DataFrame) -> dict[str, Any]:
    """Get basic statistics about a DataFrame.
    
    Args:
        df: Polars DataFrame to analyze.
        
    Returns:
        Dictionary with basic statistics.
    """
    stats = {
        "num_rows": len(df),
        "num_columns": len(df.columns),
        "columns": df.columns,
        "dtypes": {col: str(dtype) for col, dtype in zip(df.columns, df.dtypes)},
        "null_counts": df.null_count().to_dicts()[0] if len(df) > 0 else {},
        "memory_usage_mb": df.estimated_size("mb"),
    }
    
    # Get numeric column statistics
    numeric_cols = [col for col, dtype in zip(df.columns, df.dtypes) 
                    if dtype in [pl.Int64, pl.Int32, pl.Float64, pl.Float32]]
    if numeric_cols:
        stats["numeric_summary"] = df.select(numeric_cols).describe().to_dicts()
    
    return stats


def explore_index_structure(df: pl.DataFrame, index_name: str) -> None:
    """Print exploration summary for an index.
    
    Args:
        df: Polars DataFrame to explore.
        index_name: Name of the index (for display).
    """
    print(f"\n{'='*60}")
    print(f"Exploring: {index_name}")
    print(f"{'='*60}")
    
    stats = get_basic_stats(df)
    
    print(f"\nBasic Info:")
    print(f"  Rows: {stats['num_rows']:,}")
    print(f"  Columns: {stats['num_columns']}")
    print(f"  Memory: {stats['memory_usage_mb']:.2f} MB")
    
    print(f"\nColumns ({len(stats['columns'])}):")
    for col in stats['columns']:
        dtype = stats['dtypes'][col]
        null_count = stats['null_counts'].get(col, 0)
        null_pct = (null_count / stats['num_rows'] * 100) if stats['num_rows'] > 0 else 0
        print(f"  - {col}: {dtype} (nulls: {null_count} ({null_pct:.1f}%))")
    
    # Show sample rows
    print(f"\nSample Data (first 3 rows):")
    print(df.head(3))
    
    # Show numeric summary if available
    if "numeric_summary" in stats and stats["numeric_summary"]:
        print(f"\nNumeric Summary:")
        summary_df = pl.DataFrame(stats["numeric_summary"])
        print(summary_df)


def get_unique_values(df: pl.DataFrame, column: str, limit: int = 20) -> list:
    """Get unique values from a column.
    
    Args:
        df: Polars DataFrame.
        column: Column name.
        limit: Maximum number of unique values to return.
        
    Returns:
        List of unique values.
    """
    if column not in df.columns:
        return []
    
    unique_vals = df[column].unique().to_list()
    return unique_vals[:limit] if len(unique_vals) > limit else unique_vals


def explore_nested_fields(df: pl.DataFrame, index_name: str) -> None:
    """Explore nested/array fields in the DataFrame.
    
    Args:
        df: Polars DataFrame to explore.
        index_name: Name of the index.
    """
    print(f"\n{'='*60}")
    print(f"Nested Fields Exploration: {index_name}")
    print(f"{'='*60}")
    
    # Check for common nested field patterns
    nested_patterns = ["LocationDetails", "PurchaseOrderDetails", "BinLocations"]
    
    for pattern in nested_patterns:
        matching_cols = [col for col in df.columns if pattern.lower() in col.lower()]
        if matching_cols:
            print(f"\nFound columns matching '{pattern}':")
            for col in matching_cols:
                # Sample a few rows to see structure
                sample = df.select(col).head(5)
                print(f"  - {col}:")
                for idx, val in enumerate(sample[col]):
                    if val is not None:
                        if isinstance(val, (list, dict)):
                            print(f"    Row {idx}: {type(val).__name__} with {len(val) if hasattr(val, '__len__') else '?'} items")
                        else:
                            print(f"    Row {idx}: {type(val).__name__} = {str(val)[:100]}")


def compare_indices(indices: list[str], data_dir: str | Path | None = None) -> None:
    """Compare basic statistics across multiple indices.
    
    Args:
        indices: List of index names to compare.
        data_dir: Directory containing raw data files.
    """
    print(f"\n{'='*60}")
    print("Index Comparison")
    print(f"{'='*60}\n")
    
    comparison_data = []
    
    for index_name in indices:
        try:
            df = load_raw_data(index_name, data_dir)
            stats = get_basic_stats(df)
            comparison_data.append({
                "index": index_name,
                "rows": stats["num_rows"],
                "columns": stats["num_columns"],
                "memory_mb": round(stats["memory_usage_mb"], 2),
            })
        except FileNotFoundError as e:
            print(f"Warning: {e}")
    
    if comparison_data:
        comparison_df = pl.DataFrame(comparison_data)
        print(comparison_df)
        
        print(f"\nTotal:")
        print(f"  Total rows: {sum(d['rows'] for d in comparison_data):,}")
        print(f"  Total memory: {sum(d['memory_mb'] for d in comparison_data):.2f} MB")
