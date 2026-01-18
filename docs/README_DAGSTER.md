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
- DataFrame with columns: `part_number`, `location`, `quantity_available`, `quantity_on_hand`, `avg_daily_consumption`, `days_to_stockout`, `is_out_of_stock`, `has_consumption_data`, `datetime_updated`

**Details:** See `src/dimensions/README.md` for full documentation.

### Planned Dimensions

#### 3. Reorder Recommendation (`reorder_recommendation`)

Recommends reorder when PartLeadTime > time_to_stockout per location.

**Input Fields:**
- From `time_to_stockout` dimension
- From `part_receipts`: `PartNumber`, `Location`, `PartLeadTime`

**Output:**
- DataFrame with columns: `part_number`, `location`, `recommend_reorder`, `time_to_stockout`, `part_lead_time`, `urgency_score`

### Proposed Dimensions

#### 4. Consumption Velocity (`consumption_velocity`)

Monthly consumption rate and trend (increasing/decreasing) per location.

**Input Fields:**
- From `sales_history`: `PartNumber`, `Location`, `Quantity`, `Date`

**Output:**
- DataFrame with columns: `part_number`, `location`, `monthly_consumption`, `consumption_trend`, `avg_monthly_consumption`

**Note:** This is different from `consumption_per_part_location`, which calculates average daily consumption over the full period.

#### 5. Parts Out of Stock (`parts_out_of_stock`)

Identifies which parts are currently out of stock (QuantityAvailable <= 0) at any location.

**Input Fields:**
- From `raw_qoh_history`: `PartNumber`, `LocationDetails.Location`, `LocationDetails.QuantityAvailable`, `LocationDetails.QuantityOnHand`

**Output:**
- DataFrame with columns: `part_number`, `location`, `quantity_available`, `quantity_on_hand`, `description`, `sku`, `datetime_updated`

#### 6. Location Priority (`location_priority`)

Priority score based on backorder dollar value, customer type, and order fill rate per location.

**Input Fields:**
- From `sales_backorders`: `PartNumber`, `Location`, `BackOrderDollarAmount`, `CustomerType`, `OrderFillRate`, `QuantityBackOrdered`
- From `parts_out_of_stock` dimension

**Output:**
- DataFrame with columns: `part_number`, `location`, `priority_score`, `backorder_dollar_value`, `customer_type_priority`, `fill_rate_impact`

#### 7. Backorder Impact Severity (`backorder_impact_severity`)

Severity of backorders based on dollar value, customer type, and fill rate per location.

**Input Fields:**
- From `sales_backorders`: `PartNumber`, `Location`, `BackOrderDollarAmount`, `CustomerType`, `OrderFillRate`, `QuantityBackOrdered`

**Output:**
- DataFrame with columns: `part_number`, `location`, `severity_score`, `backorder_dollar_value`, `customer_type`, `fill_rate`, `quantity_backordered`

#### 8. Supplier Reliability Per Location (`supplier_reliability_per_location`)

Supplier performance metrics (lead time variance, on-time delivery rate) per location.

**Input Fields:**
- From `part_receipts`: `PartNumber`, `Location`, `Supplier`, `PartLeadTime`, `DateReleased`, `DateReceived`

**Output:**
- DataFrame with columns: `part_number`, `location`, `supplier`, `reliability_score`, `avg_lead_time`, `lead_time_variance`, `on_time_delivery_rate`

#### 9. PO Coverage Adequacy (`po_coverage_adequacy`)

Checks if existing PO covers demand gap until arrival per location.

**Input Fields:**
- From `time_to_stockout` dimension
- From `part_receipts`: `PartNumber`, `Location`, `QuantityRemaining`
- From `sales_backorders`: `PurchaseOrderDetails.ExpectedArrivalDates`, `PurchaseOrderDetails.ExpectedArrivalDates.ExpectedArrivalQty`, `PurchaseOrderDetails.Location`
- From `consumption_velocity` dimension

**Output:**
- DataFrame with columns: `part_number`, `location`, `coverage_adequate`, `outstanding_po_quantity`, `days_until_arrival`, `consumption_until_arrival`, `coverage_ratio`

#### 10. Expected Arrival Coverage (`expected_arrival_coverage`)

Checks if expected PO arrivals will cover demand between now and arrival per location.

**Input Fields:**
- From `time_to_stockout` dimension
- From `sales_backorders`: `PurchaseOrderDetails.ExpectedArrivalDates`, `PurchaseOrderDetails.ExpectedArrivalDates.ExpectedArrivalQty`, `PurchaseOrderDetails.Location`
- From `consumption_velocity` dimension

**Output:**
- DataFrame with columns: `part_number`, `location`, `will_cover_demand`, `days_until_arrival`, `arrival_quantity`, `consumption_until_arrival`, `coverage_ratio`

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

2. Create an asset in `src/assets/dimension_assets.py` that:
   - Uses the calculation function
   - Converts records to Polars DataFrame
   - Defines dependencies on other assets

3. Add the asset to `src/definitions.py` (already included via `load_assets_from_modules`)

## Dimension Dependencies

Dimensions build on each other:
- **Raw data assets** (`raw_qoh_history`, `raw_sales_history`, etc.) download data from Elasticsearch to local Parquet files
- **Simple dimensions** (e.g., `consumption_per_part_location`) process raw data
- **Complex dimensions** (e.g., `time_to_stockout`) combine base data with other dimensions
- **Operational dimensions** (e.g., `reorder_recommendation`) combine multiple dimensions for decision-making

**Current dependency chain:**
```
raw_sales_history → consumption_per_part_location
raw_qoh_history + consumption_per_part_location → time_to_stockout
```

See `src/dimensions/README.md` for detailed dimension documentation.
