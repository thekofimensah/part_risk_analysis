# Dagster Graph for Parts Risk Scoring

This directory contains a Dagster graph that processes input fields from Elasticsearch indices and combines them into location-specific, operational dimensions for parts inventory management.

## Structure

- `src/assets/` - Dagster assets for data loading and dimension calculation
- `src/dimensions/` - Dimension calculation logic
- `src/elasticsearch_client.py` - Elasticsearch query utilities
- `src/config.py` - Configuration and logging setup

## Current Dimensions

All dimensions are calculated **per part per location** for operational decision-making.

### Existing Dimensions

#### 1. Parts Out of Stock (`parts_out_of_stock`)

Identifies which parts are currently out of stock (QuantityAvailable <= 0) at any location.

**Input Fields:**
- `qoh_history.PartNumber`
- `qoh_history.LocationDetails.Location`
- `qoh_history.LocationDetails.QuantityAvailable`
- `qoh_history.LocationDetails.QuantityOnHand`

**Output:**
- DataFrame with columns: `part_number`, `location`, `quantity_available`, `quantity_on_hand`, `description`, `sku`, `datetime_updated`

#### 2. Time to Stockout (`time_to_stockout`)

Calculates when parts will run out of stock per location based on current inventory and consumption rate.

**Input Fields:**
- From `qoh_history`: `PartNumber`, `LocationDetails.Location`, `LocationDetails.QuantityAvailable`, `LocationDetails.QuantityOnHand`, `DateTimeUpdated`
- From `sales_history`: `PartNumber`, `Location`, `Quantity`, `Date`
- From `consumption_velocity` dimension

**Output:**
- DataFrame with columns: `part_number`, `location`, `quantity_available`, `daily_consumption`, `days_to_stockout`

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

#### 5. Location Priority (`location_priority`)

Priority score based on backorder dollar value, customer type, and order fill rate per location.

**Input Fields:**
- From `sales_backorders`: `PartNumber`, `Location`, `BackOrderDollarAmount`, `CustomerType`, `OrderFillRate`, `QuantityBackOrdered`
- From `parts_out_of_stock` dimension

**Output:**
- DataFrame with columns: `part_number`, `location`, `priority_score`, `backorder_dollar_value`, `customer_type_priority`, `fill_rate_impact`

#### 6. Backorder Impact Severity (`backorder_impact_severity`)

Severity of backorders based on dollar value, customer type, and fill rate per location.

**Input Fields:**
- From `sales_backorders`: `PartNumber`, `Location`, `BackOrderDollarAmount`, `CustomerType`, `OrderFillRate`, `QuantityBackOrdered`

**Output:**
- DataFrame with columns: `part_number`, `location`, `severity_score`, `backorder_dollar_value`, `customer_type`, `fill_rate`, `quantity_backordered`

#### 7. Supplier Reliability Per Location (`supplier_reliability_per_location`)

Supplier performance metrics (lead time variance, on-time delivery rate) per location.

**Input Fields:**
- From `part_receipts`: `PartNumber`, `Location`, `Supplier`, `PartLeadTime`, `DateReleased`, `DateReceived`

**Output:**
- DataFrame with columns: `part_number`, `location`, `supplier`, `reliability_score`, `avg_lead_time`, `lead_time_variance`, `on_time_delivery_rate`

#### 8. PO Coverage Adequacy (`po_coverage_adequacy`)

Checks if existing PO covers demand gap until arrival per location.

**Input Fields:**
- From `time_to_stockout` dimension
- From `part_receipts`: `PartNumber`, `Location`, `QuantityRemaining`
- From `sales_backorders`: `PurchaseOrderDetails.ExpectedArrivalDates`, `PurchaseOrderDetails.ExpectedArrivalDates.ExpectedArrivalQty`, `PurchaseOrderDetails.Location`
- From `consumption_velocity` dimension

**Output:**
- DataFrame with columns: `part_number`, `location`, `coverage_adequate`, `outstanding_po_quantity`, `days_until_arrival`, `consumption_until_arrival`, `coverage_ratio`

#### 9. Expected Arrival Coverage (`expected_arrival_coverage`)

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
- Base data loading assets provide raw data
- Simple dimensions (e.g., `consumption_velocity`) process raw data
- Complex dimensions (e.g., `time_to_stockout`) combine base data with other dimensions
- Operational dimensions (e.g., `reorder_recommendation`) combine multiple dimensions for decision-making

See `docs/DAGSTER_GRAPH.md` for the complete dependency graph.
