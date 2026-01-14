# Data Exploration Notebooks

This directory contains Jupyter notebooks for exploring the raw data downloaded from Elasticsearch.

## Prerequisites

1. Install Jupyter:
   ```bash
   pip install jupyter
   ```

2. Ensure raw data files exist in `data/raw/`:
   - Run the download script: `python scripts/download_raw_data.py`
   - Or use Dagster: `dagster asset materialize -f src/definitions.py --select raw_*`

## Notebooks

### 01_explore_raw_data.ipynb

Comprehensive exploration of all raw data indices:
- Overview comparison of all indices
- Detailed exploration of each index:
  - `qoh_history` - Inventory levels
  - `sales_backorders` - Backorder snapshots
  - `sales_history` - Monthly consumption
  - `part_receipts` - Inventory receipts
- Cross-index analysis (e.g., PartNumber overlap)

## Usage

1. Start Jupyter:
   ```bash
   jupyter notebook
   ```

2. Open `01_explore_raw_data.ipynb`

3. Run cells sequentially to explore the data

## Exploration Module

The `src.exploration` module provides utilities for data exploration:

- `load_raw_data(index_name)` - Load a Parquet file
- `explore_index_structure(df, index_name)` - Print detailed structure info
- `explore_nested_fields(df, index_name)` - Explore nested/array fields
- `compare_indices(indices)` - Compare multiple indices
- `get_basic_stats(df)` - Get statistics dictionary
- `get_unique_values(df, column)` - Get unique values from a column

## Data Location

Raw data files are stored in `data/raw/`:
- `qoh_history_sample.parquet`
- `sales_backorders_sample.parquet`
- `sales_history_sample.parquet`
- `part_receipts_sample.parquet`
