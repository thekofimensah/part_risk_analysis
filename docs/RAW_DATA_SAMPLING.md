# Raw Data Sampling Strategy

Raw Elasticsearch data is downloaded via **part-number-based sampling**: instead of a fixed cap of random documents, we choose a fixed set of ~1000 part numbers and fetch **full history** for those parts from every index. The same part-number set is used across all indices so the sample is consistent.

## Design

### Goals

- **Full history per part**: For each chosen part number, get every document (all dates, all locations), not a random slice.
- **Consistent across indices**: The same ~1000 part numbers are used for `qoh_history`, `sales_history`, `sales_backorders`, and `part_receipts`.
- **Deterministic and comparable**: Part numbers are chosen by alphanumeric sort on a seed index, so the “delimiter” (first N after sort) is reproducible.

### How part numbers are chosen

1. **Seed index**: One index is used to define the universe of part numbers. Default is `sales_history` (parts with consumption history).
2. **Distinct part numbers**: A terms aggregation on `PartNumber.keyword` returns distinct part numbers (up to 65 535).
3. **Sort**: Part numbers are sorted alphanumerically in Python.
4. **Delimiter**: The first `target_part_count` (default 1000) part numbers form the sample set. No random sampling.

### Per-index fetch

For each index (`qoh_history`, `sales_history`, `sales_backorders`, `part_receipts`):

- Query: `{"query": {"terms": {"PartNumber.keyword": <selected_part_numbers>}}}`
- Scroll: Fetch **all** matching documents (no document cap per index beyond a high safety ceiling).
- Output: Same Parquet paths as before (`*_sample.parquet` in `output_dir`).

## Assets and flow

1. **`raw_part_number_sample`**  
   - Connects to Elasticsearch, runs terms agg on `seed_index`, sorts, takes first `target_part_count`, writes `output_dir/part_number_sample.parquet` (single column `PartNumber`).  
   - No upstream assets.

2. **`raw_qoh_history`**, **`raw_sales_history`**, **`raw_sales_backorders`**, **`raw_part_receipts`**  
   - Each depends on `raw_part_number_sample` (Dagster `deps=[raw_part_number_sample]`).  
   - At run time, loads the part list from `output_dir/part_number_sample.parquet`, builds a `terms` query with that list, and scrolls the index for all matching docs.  
   - Writes the same Parquet file names as before.

Materialize `raw_part_number_sample` before any of the index assets (the script does this by including it first in the asset list).

## Configuration

`RawDataDownloadConfig` (and env-driven script defaults):

| Field               | Default           | Meaning                                                                 |
|---------------------|-------------------|-------------------------------------------------------------------------|
| `seed_index`        | `"sales_history"`  | Index used for the terms aggregation to get distinct part numbers.    |
| `target_part_count` | `1000`            | Number of part numbers to keep after alphanumeric sort (the delimiter). |
| `output_dir`        | `"data/raw"`      | Directory for `part_number_sample.parquet` and all `*_sample.parquet`. |
| `scroll_size`       | `10000`           | Scroll batch size (Elasticsearch limit).                                |
| `part_number_field` | `"PartNumber.keyword"` | Field used in terms agg and terms query. Must match index mapping. |

ES connection fields (`elasticsearch_host`, `elasticsearch_port`, `elasticsearch_username`, `elasticsearch_password`) are inherited from `ElasticsearchAssetConfig`.

## Field consistency across indices

All four indices use `PartNumber` with a `.keyword` subfield in their mappings, so `PartNumber.keyword` is used for:

- Terms aggregation in `get_distinct_part_numbers` (seed index).
- Terms query in `_scroll_by_part_numbers` (all four indices).

## Verification

- After a run, `data/raw/part_number_sample.parquet` should have one column `PartNumber` and ~1000 rows.
- Each `*_sample.parquet` should contain only documents whose `PartNumber` is in that set.
- For the same `seed_index` and `target_part_count`, reruns produce the same part set and thus comparable samples.
