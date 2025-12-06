# Dagster Graph Structure

## Graph Overview

The Dagster graph processes input fields from Elasticsearch indices and combines them into simple dimensions.

## Asset Dependencies

```
┌─────────────────────┐
│ latest_inventory    │  (loads qoh_history)
└──────────┬──────────┘
           │
           ▼
┌─────────────────────┐
│ parts_out_of_stock  │  (dimension: stockout status)
└─────────────────────┘

┌─────────────────────┐
│ current_backorders  │  (loads sales_backorders)
└─────────────────────┘
```

## Assets

### 1. `latest_inventory`
- **Group**: `inventory`
- **Source**: `qoh_history` Elasticsearch index
- **Description**: Loads the latest inventory snapshot for each part
- **Output**: Polars DataFrame with inventory data

### 2. `parts_out_of_stock`
- **Group**: `dimensions`
- **Dependencies**: `latest_inventory`
- **Description**: Calculates which parts are currently out of stock (QuantityAvailable <= 0)
- **Input Fields**:
  - `PartNumber`
  - `LocationDetails.Location`
  - `LocationDetails.QuantityAvailable`
  - `LocationDetails.QuantityOnHand`
- **Output**: Polars DataFrame with stockout records

### 3. `current_backorders`
- **Group**: `backorders`
- **Source**: `sales_backorders` Elasticsearch index
- **Description**: Loads current backorder data
- **Output**: Polars DataFrame with backorder records

## Dimension: Parts Out of Stock

This dimension answers: **"Which parts are out of stock right now?"**

### Logic
- A part is considered out of stock if `QuantityAvailable <= 0` at any location
- Processes `LocationDetails` array to check each location separately
- Returns per-part-per-location records

### Output Schema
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

## Next Steps (Iterative Development)

As mentioned in ProjectProposal.txt, we start simple and iterate:

1. ✅ **Which parts are out of stock now?** (implemented)
2. ⏭️ **How was their PO ordering done, and was it done correctly?**
   - Compare `part_receipts` with `sales_backorders.PurchaseOrderDetails`
   - Analyze lead times, quantities, timing
3. ⏭️ **Days of supply remaining**
   - Combine `qoh_history` with `sales_history` consumption rates
4. ⏭️ **Cascading impact (kit components)**
   - Use `sales_backorders.MissingComponents` to identify kit dependencies

## Running the Graph

```bash
# Start Dagster UI
dagster dev -f src/definitions.py

# Materialize specific asset
dagster asset materialize -f src/definitions.py -s parts_out_of_stock

# Materialize all assets
dagster asset materialize -f src/definitions.py
```

