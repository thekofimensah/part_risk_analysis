# Dagster Graph Structure

## Graph Overview

The Dagster graph processes input fields from Elasticsearch indices and combines them into location-specific, operational dimensions for parts inventory management. All dimensions are calculated per part per location.

## Asset Dependencies

```
┌─────────────────────┐
│ latest_inventory    │  (loads qoh_history)
└──────────┬──────────┘
           │
           ├─────────────────────────────┐
           │                             │
           ▼                             ▼
┌─────────────────────┐      ┌─────────────────────┐
│ parts_out_of_stock  │      │ current_backorders  │  (loads sales_backorders)
└─────────────────────┘      └──────────┬──────────┘
                                         │
┌─────────────────────┐                 │
│ sales_history       │  (loads sales_history)     │
└──────────┬──────────┘                 │
           │                             │
           ▼                             │
┌─────────────────────┐                 │
│ consumption_velocity│                 │
└──────────┬──────────┘                 │
           │                             │
           ├─────────────────────────────┤
           │                             │
           ▼                             ▼
┌─────────────────────┐      ┌─────────────────────┐
│ time_to_stockout    │      │ location_priority    │
└──────────┬──────────┘      └─────────────────────┘
           │
           ├─────────────────────────────┐
           │                             │
           ▼                             ▼
┌─────────────────────┐      ┌─────────────────────┐
│ reorder_recommendation│    │ backorder_impact_severity│
└─────────────────────┘      └─────────────────────┘
           │
           ├─────────────────────────────┐
           │                             │
           ▼                             ▼
┌─────────────────────┐      ┌─────────────────────┐
│ po_coverage_adequacy│      │ expected_arrival_coverage│
└─────────────────────┘      └─────────────────────┘

┌─────────────────────┐
│ part_receipts       │  (loads part_receipts)
└──────────┬──────────┘
           │
           ▼
┌─────────────────────┐
│ supplier_reliability_per_location│
└─────────────────────┘
```

## Data Loading Assets

### 1. `latest_inventory`
- **Group**: `inventory`
- **Source**: `qoh_history` Elasticsearch index
- **Description**: Loads the latest inventory snapshot for each part
- **Output**: Polars DataFrame with inventory data

### 2. `current_backorders`
- **Group**: `backorders`
- **Source**: `sales_backorders` Elasticsearch index
- **Description**: Loads current backorder data
- **Output**: Polars DataFrame with backorder records

### 3. `sales_history`
- **Group**: `sales_history`
- **Source**: `sales_history` Elasticsearch index
- **Description**: Loads monthly consumption data by location
- **Output**: Polars DataFrame with sales history records

### 4. `part_receipts`
- **Group**: `part_receipts`
- **Source**: `part_receipts` Elasticsearch index
- **Description**: Loads inventory received from suppliers
- **Output**: Polars DataFrame with part receipt records

## Dimension Assets

### Existing Dimensions

#### 1. `parts_out_of_stock`
- **Group**: `dimensions`
- **Dependencies**: `latest_inventory`
- **Description**: Calculates which parts are currently out of stock (QuantityAvailable <= 0) per location
- **Input Fields**:
  - `PartNumber`
  - `LocationDetails.Location`
  - `LocationDetails.QuantityAvailable`
  - `LocationDetails.QuantityOnHand`
- **Output**: Polars DataFrame with stockout records per part per location

#### 2. `time_to_stockout`
- **Group**: `dimensions`
- **Dependencies**: `latest_inventory`, `consumption_velocity`
- **Description**: Calculates when parts will run out of stock per location based on current inventory and consumption rate
- **Input Fields**:
  - From `qoh_history`: `PartNumber`, `LocationDetails.Location`, `LocationDetails.QuantityAvailable`, `LocationDetails.QuantityOnHand`, `DateTimeUpdated`
  - From `sales_history`: `PartNumber`, `Location`, `Quantity`, `Date`
- **Output**: Polars DataFrame with days to stockout per part per location

#### 3. `reorder_recommendation`
- **Group**: `dimensions`
- **Dependencies**: `time_to_stockout`, `part_receipts`
- **Description**: Recommends reorder when PartLeadTime > time_to_stockout per location
- **Input Fields**:
  - From `time_to_stockout` dimension
  - From `part_receipts`: `PartNumber`, `Location`, `PartLeadTime`
- **Output**: Polars DataFrame with reorder recommendations per part per location

### Proposed Dimensions

#### 4. `consumption_velocity`
- **Group**: `dimensions`
- **Dependencies**: `sales_history`
- **Description**: Calculates monthly consumption rate and trend (increasing/decreasing) per location
- **Input Fields**:
  - From `sales_history`: `PartNumber`, `Location`, `Quantity`, `Date`
- **Output**: Polars DataFrame with consumption velocity records per part per location

#### 5. `location_priority`
- **Group**: `dimensions`
- **Dependencies**: `current_backorders`, `parts_out_of_stock`
- **Description**: Priority score based on backorder dollar value, customer type, and order fill rate per location
- **Input Fields**:
  - From `sales_backorders`: `PartNumber`, `Location`, `BackOrderDollarAmount`, `CustomerType`, `OrderFillRate`, `QuantityBackOrdered`
  - From `parts_out_of_stock` dimension
- **Output**: Polars DataFrame with location priority scores per part per location

#### 6. `backorder_impact_severity`
- **Group**: `dimensions`
- **Dependencies**: `current_backorders`
- **Description**: Severity of backorders based on dollar value, customer type, and fill rate per location
- **Input Fields**:
  - From `sales_backorders`: `PartNumber`, `Location`, `BackOrderDollarAmount`, `CustomerType`, `OrderFillRate`, `QuantityBackOrdered`
- **Output**: Polars DataFrame with backorder impact severity records per part per location

#### 7. `supplier_reliability_per_location`
- **Group**: `dimensions`
- **Dependencies**: `part_receipts`
- **Description**: Supplier performance metrics (lead time variance, on-time delivery rate) per location
- **Input Fields**:
  - From `part_receipts`: `PartNumber`, `Location`, `Supplier`, `PartLeadTime`, `DateReleased`, `DateReceived`
- **Output**: Polars DataFrame with supplier reliability records per part per location

#### 8. `po_coverage_adequacy`
- **Group**: `dimensions`
- **Dependencies**: `time_to_stockout`, `part_receipts`, `current_backorders`, `consumption_velocity`
- **Description**: Checks if existing PO covers demand gap until arrival per location
- **Input Fields**:
  - From `time_to_stockout` dimension
  - From `part_receipts`: `PartNumber`, `Location`, `QuantityRemaining`
  - From `sales_backorders`: `PurchaseOrderDetails.ExpectedArrivalDates`, `PurchaseOrderDetails.ExpectedArrivalDates.ExpectedArrivalQty`, `PurchaseOrderDetails.Location`
  - From `consumption_velocity` dimension
- **Output**: Polars DataFrame with PO coverage adequacy records per part per location

#### 9. `expected_arrival_coverage`
- **Group**: `dimensions`
- **Dependencies**: `time_to_stockout`, `current_backorders`, `consumption_velocity`
- **Description**: Checks if expected PO arrivals will cover demand between now and arrival per location
- **Input Fields**:
  - From `time_to_stockout` dimension
  - From `sales_backorders`: `PurchaseOrderDetails.ExpectedArrivalDates`, `PurchaseOrderDetails.ExpectedArrivalDates.ExpectedArrivalQty`, `PurchaseOrderDetails.Location`
  - From `consumption_velocity` dimension
- **Output**: Polars DataFrame with expected arrival coverage records per part per location

## Dimension Relationships

- `consumption_velocity` → `time_to_stockout` (enhances consumption rate calculation)
- `time_to_stockout` → `reorder_recommendation` (compares to lead time)
- `time_to_stockout` → `po_coverage_adequacy` (demand until stockout)
- `time_to_stockout` → `expected_arrival_coverage` (consumption rate)
- `parts_out_of_stock` → `location_priority` (informs stockout status)
- `parts_out_of_stock` → `backorder_impact_severity` (informs stockout context)
- `supplier_reliability_per_location` → `reorder_recommendation` (informs supplier risk)

## Running the Graph

```bash
# Start Dagster UI
dagster dev -f src/definitions.py

# Materialize specific asset
dagster asset materialize -f src/definitions.py -s parts_out_of_stock

# Materialize all assets
dagster asset materialize -f src/definitions.py
```

## Output Schema Examples

### parts_out_of_stock
```python
{
    "part_number": str,
    "location": str,
    "quantity_available": int,  # <= 0 for stockouts
    "quantity_on_hand": int,
    "description": str,
    "sku": str,
    "datetime_updated": str,
}
```

### time_to_stockout
```python
{
    "part_number": str,
    "location": str,
    "quantity_available": int,
    "daily_consumption": float,
    "days_to_stockout": float | None,  # None if no consumption
}
```

### reorder_recommendation
```python
{
    "part_number": str,
    "location": str,
    "recommend_reorder": bool,
    "time_to_stockout": float | None,
    "part_lead_time": float,
    "urgency_score": float,  # 0-1, higher = more urgent
}
```
