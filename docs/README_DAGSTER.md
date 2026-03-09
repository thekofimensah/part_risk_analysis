# Dagster Graph for Parts Risk Scoring

This directory contains a Dagster graph that processes input fields from Elasticsearch indices and combines them into location-specific, operational dimensions for parts inventory management.

## Structure

- `src/assets/` - Dagster assets for data loading and dimension calculation
- `src/dimensions/` - Dimension calculation logic
- `src/elasticsearch_client.py` - Elasticsearch query utilities
- `src/config.py` - Configuration and logging setup

## Current Dimensions

All dimensions are calculated **per part per location** for operational decision-making.

### Raw Data Assets

#### 1. Raw Data Downloads (`raw_qoh_history`, `raw_sales_backorders`, `raw_sales_history`, `raw_part_receipts`)

Download raw data from Elasticsearch indices to local Parquet files for efficient processing.

**Assets:**
- `raw_qoh_history`: Inventory levels per location (from `qoh_history` index)
- `raw_sales_backorders`: Current backorder snapshots (from `sales_backorders` index)
- `raw_sales_history`: Monthly consumption by location (from `sales_history` index)
- `raw_part_receipts`: Inventory received from suppliers (from `part_receipts` index)

**Output:**
- Parquet files in `data/raw/` directory

### Implemented Dimensions

#### 1. Consumption Per Part Location (`consumption_per_part_location`)

Calculates average daily consumption per part number per location based on historical sales data.

**Input:**
- `raw_sales_history`: Monthly consumption data from `sales_history` index

**Output:**
- DataFrame with columns: `part_number`, `location`, `total_quantity`, `total_days`, `avg_daily_consumption`, `num_months`, `first_date`, `last_date`

**Details:** See `src/dimensions/README.md` for full documentation.

#### 2. Time to Stockout (`time_to_stockout`)

Calculates days until stockout per part number per location by combining current inventory levels with average daily consumption rates.

**Input:**
- `raw_qoh_history`: Current inventory levels per location
- `consumption_per_part_location`: Average daily consumption rates

**Output:**
- DataFrame with columns: `part_number`, `location`, `quantity_available`, `total_availability`, `avg_daily_consumption`, `days_to_stockout`, `is_out_of_stock`, `has_consumption_data`, `datetime_updated`

**Details:** See `src/dimensions/README.md` for full documentation.

### Implemented Dimensions (continued)

#### 3. Parts Out of Stock (`parts_out_of_stock`)

Identifies which parts are currently out of stock (QuantityAvailable <= 0) at any location.

**Input:**
- `raw_qoh_history`: Current inventory levels per location

**Output:**
- DataFrame with columns: `part_number`, `location`, `quantity_available`, `total_availability`, `datetime_updated`

**Details:** See `src/dimensions/README.md` for full documentation.

#### 4. Consumption (includes trend; former consumption_velocity merged)

Monthly consumption rate and trend (increasing/decreasing) per location.

**Input:**
- `raw_sales_history`: Monthly consumption data

**Output:**
- DataFrame with columns: `part_number`, `location`, `avg_monthly_consumption`, `consumption_trend`, `num_months`, `first_date`, `last_date`, `recent_avg_consumption`, `previous_avg_consumption`

**Details:** See `src/dimensions/README.md` for full documentation.

#### 5. Location Priority (`location_priority`)

Priority score based on backorder dollar value, customer type, and order fill rate per location.

**Input:**
- `raw_sales_backorders`: Backorder data
- `parts_out_of_stock`: Stockout status (optional)

**Output:**
- DataFrame with columns: `part_number`, `location`, `priority_score`, `backorder_dollar_value`, `customer_type_priority`, `fill_rate_impact`, `quantity_backordered`, `is_out_of_stock`

**Details:** See `src/dimensions/README.md` for full documentation.

#### 6. Backorder Impact Severity (`backorder_impact_severity`)

Severity of backorders based on dollar value, customer type, and fill rate per location. When `location_priority` is provided, the same backorder dollar amount is weighted by location priority (higher-priority locations get higher severity).

**Input:**
- `raw_sales_backorders`: Backorder data
- `location_priority`: Priority score per part-location (used to weight severity when available)

**Output:**
- DataFrame with columns: `part_number`, `location`, `severity_score`, `backorder_dollar_value`, `customer_type`, `fill_rate`, `quantity_backordered`

**Details:** See `src/dimensions/README.md` for full documentation.

#### 7. Supplier Reliability Per Location (`supplier_reliability_per_location`)

Supplier performance metrics (lead time variance, on-time delivery rate) per part per location per supplier.

**Note:** If Location column is missing from `part_receipts` data, calculations may be per part-supplier only (not per location). This is a limitation when location data is unavailable.

**Input:**
- `raw_part_receipts`: Receipt history with lead times

**Output:**
- DataFrame with columns: `part_number`, `location`, `supplier`, `reliability_score`, `avg_lead_time`, `lead_time_variance`, `on_time_delivery_rate`, `total_receipts`

**Details:** See `src/dimensions/README.md` for full documentation.

#### 8. Reorder Recommendation (`reorder_recommendation`)

Recommends reorder when PartLeadTime > time_to_stockout per part per location. Uses PO coverage and expected arrival coverage so covered part-locations do not get recommend_reorder; uses backorder severity for prioritization (reorder_priority = 0.6*urgency_score + 0.4*severity_score).

**Note:** Location information is preserved from `time_to_stockout` dimension even when `part_receipts` data doesn't have Location column. Lead times are joined on part_number, then location is preserved from time_to_stockout.

**Input:**
- `time_to_stockout`: Time to stockout dimension
- `raw_part_receipts`: Lead time data
- `po_coverage_adequacy`: Coverage adequate/marginal
- `expected_arrival_coverage`: Will arrivals cover demand
- `backorder_impact_severity`: Severity score for prioritization

**Output:**
- DataFrame with columns: `part_number`, `location`, `recommend_reorder`, `needs_attention`, `time_to_stockout`, `part_lead_time`, `urgency_score`, `severity_score`, `reorder_priority`, `backorder_dollar_value`

**Details:** See `src/dimensions/README.md` for full documentation.

#### 9. PO Coverage Adequacy (`po_coverage_adequacy`)

Checks if existing PO covers demand gap until arrival per part per location.

**Note:** Location information is preserved from `time_to_stockout` dimension even when `part_receipts` data doesn't have Location column. Outstanding PO quantities are joined on part_number, then location is preserved from time_to_stockout.

**Input:**
- `time_to_stockout`: Time to stockout dimension
- `raw_sales_backorders`: Expected arrival dates and quantities
- `raw_part_receipts`: Outstanding PO quantities
- `consumption_per_part_location`: Consumption rates

**Output:**
- DataFrame with columns: `part_number`, `location`, `coverage_adequate`, `outstanding_po_quantity`, `days_until_arrival`, `consumption_until_arrival`, `coverage_ratio`

**Details:** See `src/dimensions/README.md` for full documentation.

#### 10. Expected Arrival Coverage (`expected_arrival_coverage`)

Checks if expected PO arrivals will cover demand between now and arrival per part per location. Uses supplier reliability to widen effective consumption upper bound when suppliers are unreliable.

**Input:**
- `time_to_stockout`: Time to stockout dimension
- `raw_sales_backorders`: Expected arrival dates and quantities
- `consumption_per_part_location`: Consumption rates
- `supplier_reliability_per_location`: Reliability score (optional; widens uncertainty when low)

**Output:**
- DataFrame with columns: `part_number`, `location`, `will_cover_demand`, `days_until_arrival`, `arrival_quantity`, `consumption_until_arrival`, `effective_consumption_upper_95ci`, `coverage_ratio`

**Details:** See `src/dimensions/README.md` for full documentation.

### Planned Dimensions


## Running the Graph

1. Install dependencies:
```bash
pip install -r requirements.txt
```

2. Set environment variables for Elasticsearch connection:
```bash
export ELASTICSEARCH_HOST=your-host
export ELASTICSEARCH_PORT=9200
export ELK_ES_USERNAME=your-username  # required if authentication needed
export ELK_ES_PASSWORD=your-password  # required if authentication needed
```

3. Run Dagster UI:
```bash
dagster dev -f src/definitions.py
```

4. Materialize assets in the UI or via CLI:
```bash
# Materialize specific asset
dagster asset materialize -f src/definitions.py -s parts_out_of_stock

# Materialize all assets
dagster asset materialize -f src/definitions.py
```

## Adding New Dimensions

To add a new dimension:

1. Create a calculation function in `src/dimensions/` with:
   - A dataclass for the record type
   - A `calculate_*` function that takes input documents and returns records

2. Create an asset in `src/assets/` (e.g. a new `*_assets.py` module) that:
   - Uses the calculation function
   - Converts records to Polars DataFrame
   - Defines dependencies on other assets

3. Add the asset to `src/definitions.py` (already included via `load_assets_from_modules`)

## Dimension Dependencies

Dimensions build on each other:
- **Raw data assets** (`raw_part_number_sample`, `raw_qoh_history`, `raw_sales_history`, etc.) download data from Elasticsearch to local Parquet files. Sampling is part-number-based: ~1000 part numbers are chosen from a seed index (alphanumeric sort), then full history for those parts is fetched from each index. See [RAW_DATA_SAMPLING.md](RAW_DATA_SAMPLING.md).
- **Simple dimensions** (e.g., `consumption_per_part_location`) process raw data
- **Complex dimensions** (e.g., `time_to_stockout`) combine base data with other dimensions
- **Operational dimensions** (e.g., `reorder_recommendation`) combine multiple dimensions for decision-making

**Current dependency chain:**
```
raw_sales_history → consumption_per_part_location
raw_qoh_history → parts_out_of_stock
raw_qoh_history + consumption_per_part_location → time_to_stockout
raw_sales_backorders → location_priority (uses parts_out_of_stock)
raw_sales_backorders + location_priority → backorder_impact_severity
raw_part_receipts → supplier_reliability_per_location
time_to_stockout + raw_sales_backorders + consumption_per_part_location + supplier_reliability_per_location → expected_arrival_coverage
time_to_stockout + raw_sales_backorders + raw_part_receipts + consumption_per_part_location + supplier_reliability_per_location → po_coverage_adequacy
time_to_stockout + raw_part_receipts + po_coverage_adequacy + expected_arrival_coverage + backorder_impact_severity → reorder_recommendation
```

See `src/dimensions/README.md` for detailed dimension documentation.
