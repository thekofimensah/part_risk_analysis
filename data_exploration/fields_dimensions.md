# Dimension Field Catalog

Curated list of ELK fields that support the 5 risk scoring dimensions defined in `planing/Feasibility_Report_Parts_Risk_Scoring.txt`. Keep this file in sync with `data_exploration/scripts/index_catalog.py` and `data_exploration/elk_queries.md`.

## Dimension 1: Current Problem Severity
**Weight: 30-40% (highest priority)**  
**Status: FULLY SUPPORTED**  
**Scope: Per Part Per Location**

### Data Sources: `sales_backorders`, `qoh_history`

#### Core Metrics (Per Location):
- **Active Backorder Count**: Number of active backorders per part per location
- **Backorder Dollar Value**: Total revenue at risk per part per location
- **Current Stockout Status**: Parts with zero or negative available inventory per location
- **Order Fill Rate**: Percentage of demand satisfied per order per location
- **Location-Specific Severity**: Risk assessment at each location level

#### Fields from `sales_backorders`:
- `PartNumber`: Canonical identifier for grouping backorders by part
- `Location`: Shipping/fulfillment node experiencing the shortage (location-specific)
- `BackOrderDollarAmount`: Revenue at risk per backorder event (stored as text, may contain numeric values requiring parsing)
- `OrderFillRate`: Percent of demand satisfied per order (float type, low = high severity)
- `CustomerType`: Customer segment for prioritizing impact
- `QuantityBackOrdered`: Absolute units missing; core shortage magnitude (long type)
- `SellPrice`: Current selling price (stored as text, may contain numeric values requiring parsing)

#### Fields from `qoh_history`:
- `DateTimeUpdated`: Snapshot timestamp for current inventory positions
- `PartNumber`: Identifier shared with other indices
- `LocationDetails.Location`: Location code for location-specific analysis
- `LocationDetails.QuantityAvailable`: Location-specific sellable stock after holds (≤0 indicates stockout at this location)
- `LocationDetails.QuantityOnHand`: Location-specific total physical stock
- `LocationDetails.TotalAvailability`: Location-specific aggregate supply

---

## Dimension 2: Inventory Depletion Risk
**Weight: 20-25%**  
**Status: FULLY SUPPORTED**  
**Scope: Per Part Per Location**

### Data Sources: `qoh_history`, `sales_history`

#### Core Metrics (Per Location):
- **Days of Supply Remaining**: Current inventory / average daily consumption per location
- **Inventory Trend**: Increasing/decreasing inventory over time per location
- **Consumption Velocity**: Average monthly consumption rate per location
- **Stockout Frequency**: Historical pattern of zero-inventory periods per location

#### Fields from `sales_history`:
- `Date`: Month-end timestamp for trending and seasonality detection
- `PartNumber`: Canonical identifier joining demand with inventory
- `Location`: Warehouse code to detect regional consumption shifts (location-specific)
- `Quantity`: Monthly quantity consumed per location; baseline demand signal
- `Type`: Customer channel (`Domestic`, `Canada`, `Kits`, etc.) to slice demand mix
- `SKU`: ERP-aligned identifier for downstream integrations

#### Fields from `qoh_history`:
- `DateTimeUpdated`: Snapshot timestamp for inventory trend analysis
- `PartNumber`: Identifier shared with other indices
- `LocationDetails.Location`: Location code for location-specific analysis
- `LocationDetails.QuantityAvailable`: Location-specific sellable stock after holds (for days of supply calculation)
- `LocationDetails.QuantityOnHand`: Location-specific total physical stock (for trend analysis)
- `LocationDetails.TotalAvailability`: Location-specific aggregate supply

---

## Dimension 3: Supply Chain Risk
**Weight: 15-20%**  
**Status: FULLY SUPPORTED**  
**Scope: Per Part Per Location**

### Data Sources: `part_receipts`, `sales_backorders.PurchaseOrderDetails`

#### Core Metrics (Per Location):
- **Lead Time**: Average lead time per part/supplier per location (longer = higher risk)
- **Lead Time Variance**: Variability in lead times per location (unreliable = higher risk)
- **Outstanding PO Coverage**: Purchase order quantity vs. demand per location
- **Days Until Next Arrival**: Time until next expected receipt per location
- **Supplier Reliability**: On-time delivery rate and performance per location

#### Fields from `part_receipts`:
- `PartNumber`: Identifier for grouping receipts by part
- `Location`: Location code for location-specific supply chain analysis
- `PartLeadTime`: Rolling average lead time per part-supplier pair (long type, numeric)
- `Supplier`: Internal supplier code for benchmarking and reliability scoring
- `SupplierName`: Supplier name for reporting
- `DateReleased`: Purchase-order start date; lead-time baseline
- `DateReceived`: Actual receipt date to compute realized lead time
- `QuantityOrdered`: Ordered units; normalizes partial receipts (long type)
- `QuantityReceived`: Units received per event (long type)
- `QuantityRemaining`: Outstanding units still expected (for PO coverage, long type)
- `PONumber`: Purchase-order identifier for auditing
- `SupplierLeadTime`: Supplier-quoted lead time for expectation vs. reality checks (long type, may be empty)

#### Fields from `sales_backorders`:
- `Location`: Location where backorder occurred (for location-specific PO analysis)
- `PurchaseOrderDetails.ExpectedArrivalDates`: Expected receipt dates for outstanding POs
- `PurchaseOrderDetails.ExpectedSupplierShipDates`: Supplier ship dates for planning

---

## Dimension 4: Cascading Impact Risk
**Weight: 15-20%**  
**Status: PARTIALLY SUPPORTED (requires BOM data reconstruction)**  
**Scope: Per Part Per Location**

### Data Sources: `sales_backorders.MissingComponents`, `sales_history` (Type: Kits)

#### Core Metrics (Per Location):
- **Kit Component Status**: Missing components revealed via MissingComponents per location
- **Number of Kits Using This Part**: Count of kits that depend on this component per location
- **Component Stockout Impact**: Impact on kit buildability when part is missing per location

#### Fields from `sales_backorders`:
- `PartNumber`: Kit part number or component part number
- `Location`: Location where kit buildability is affected (location-specific)
- `KitPartNumber`: Boolean flag identifying kit demand dependent on component health
- `LocationDetails.MissingComponents.PartNumber`: Nested array of missing component part numbers (location-specific)
- `LocationDetails`: Nested object containing location-specific component status

#### Fields from `sales_history`:
- `PartNumber`: Kit part number (when Type = "Kits")
- `Location`: Location where kits are consumed (location-specific)
- `Type`: Customer channel; filter for `"Kits"` to identify kit consumption
- `Quantity`: Kit consumption quantity per location

**Note**: Full BOM structure not available. BOM relationships are inferred from:
- `MissingComponents` in backorders (shows which parts are needed for kits)
- `sales_history` with `Type: Kits` (shows kit consumption patterns)
- `KitPartNumber` flag (identifies kit parts)

---

## Dimension 5: Business Impact
**Weight: 10-15%**  
**Status: PARTIALLY SUPPORTED**  
**Scope: Per Part Per Location**

### Data Sources: `sales_backorders`, `sales_history`

#### Core Metrics (Per Location):
- **Revenue at Risk**: Total backorder dollar value per part per location
- **Average Sell Price**: Current pricing indicator per location (high-value parts = higher impact)
- **Customer Segment Impact**: Revenue at risk by customer type per location (Domestic vs Export priority)
- **Consumption by Customer Type**: Historical consumption patterns by segment per location

#### Fields from `sales_backorders`:
- `PartNumber`: Identifier for grouping revenue impact by part
- `Location`: Location where backorder occurred (location-specific revenue impact)
- `BackOrderDollarAmount`: Revenue at risk per backorder event (stored as text, may contain numeric values requiring parsing)
- `SellPrice`: Current selling price (stored as text, may contain numeric values requiring parsing)
- `CustomerType`: Customer segment for prioritizing business impact

#### Fields from `sales_history`:
- `PartNumber`: Identifier for consumption analysis
- `Location`: Location where consumption occurred (location-specific)
- `Type`: Customer channel (`Domestic`, `Canada`, `Kits`, etc.) for segment analysis
- `Quantity`: Monthly consumption quantity per location (proxy for historical revenue)
- `Date`: Month-end timestamp for trend analysis

**Note**: Full revenue history not available. Using:
- `SellPrice` from backorders (current pricing, stored as text - may require parsing)
- `BackOrderDollarAmount` (current revenue at risk, stored as text - may require parsing)
- Consumption patterns from `sales_history` (proxy for historical revenue)

---

## Historical Backorder Reconstruction
**Status: INFERRED FROM AVAILABLE DATA**

### Overview
While `sales_backorders` only contains current point-in-time data, historical backorders can be reconstructed by combining `qoh_history` (inventory snapshots) with `sales_history` (demand signals). This enables trend analysis and historical backorder frequency metrics.

### Reconstruction Method (Per Location):
1. **Identify Stockout Periods**: Use `qoh_history.LocationDetails.QuantityAvailable <= 0` to find historical stockout periods per location
2. **Match with Demand**: Cross-reference stockout periods with `sales_history` to identify demand during shortages per location
3. **Calculate Backorder Quantities**: 
   - Negative `LocationDetails.QuantityAvailable` directly indicates unmet demand (backorder quantity) at that location
   - Match consumption (`sales_history.Quantity`) during stockout periods per location to estimate backorder magnitude
4. **Track Duration**: Calculate stockout duration by tracking consecutive periods where `LocationDetails.QuantityAvailable <= 0` per location

### Data Sources: `qoh_history`, `sales_history`

#### Core Metrics (Per Location):
- **Historical Backorder Frequency**: Number of historical stockout periods per part per location
- **Average Backorder Duration**: Mean duration of stockout periods per location
- **Historical Backorder Magnitude**: Estimated backorder quantities during stockout periods per location
- **Backorder Trend**: Increasing/decreasing frequency of historical backorders per location

#### Fields from `qoh_history`:
- `DateTimeUpdated`: Snapshot timestamp for identifying stockout periods and duration
- `PartNumber`: Identifier for grouping historical backorders by part
- `LocationDetails.Location`: Location code for location-specific historical backorder analysis
- `LocationDetails.QuantityAvailable`: **Critical field** - negative values directly indicate backorder quantities (unmet demand) at this location
- `LocationDetails.QuantityOnHand`: Location-specific physical stock level during stockout periods

#### Fields from `sales_history`:
- `Date`: Month-end timestamp for matching demand with stockout periods
- `PartNumber`: Identifier for matching consumption with inventory positions
- `Location`: Location-specific demand during stockout periods
- `Quantity`: Monthly consumption quantity during stockout periods per location (estimates backorder demand)
- `Type`: Customer channel affected by historical backorders

### Limitations:
- **Temporal Granularity**: `qoh_history` snapshots may not capture all stockout events if snapshots are infrequent
- **Demand Estimation**: Monthly `sales_history` aggregation may not perfectly align with daily stockout periods
- **Backorder Value**: Cannot calculate historical `BackOrderDollarAmount` without historical pricing data
- **Customer Impact**: Cannot determine historical `CustomerType` or `OrderFillRate` from reconstructed data

### Use Cases:
- Historical backorder frequency as a risk indicator (Dimension 1 enhancement)
- Trend analysis for parts with recurring stockout patterns
- Validation of current backorder severity against historical patterns
- Identification of chronic backorder parts requiring supply chain intervention

---

## Cross-Dimension Fields

### Common Identifiers:
- `PartNumber`: Primary join key across all indices
- `Location`: Geographic/location dimension for multi-location analysis
- `SKU`: ERP-aligned identifier for downstream integrations

### Temporal Fields:
- `Date` (`sales_history`): Month-end timestamps for time series analysis
- `DateTimeUpdated` (`qoh_history`): Snapshot timestamps for inventory positions
- `DateReleased` (`part_receipts`): PO start dates
- `DateReceived` (`part_receipts`): Actual receipt dates
- `DateTimeInvoiced` (`sales_backorders`): Timestamp anchor for availability-over-time analysis

### Additional Context Fields:
- `Region` (`sales_backorders`): Sales region metadata for geo clustering
- `OrderSource` (`sales_backorders`): Intake channel (Web, EDI, Manual, Transfer)
- `LocationDetails.Location` (`qoh_history`): Location code for location-specific analysis (REQUIRED - use this instead of aggregate fields)
- `LocationDetails.QuantityOnHand` (`qoh_history`): Location-level stock counts (REQUIRED - use this instead of top-level QuantityOnHand)
- `LocationDetails.QuantityAvailable` (`qoh_history`): Location-level sellable units (REQUIRED - use this instead of top-level QuantityAvailable)
- `LocationDetails.TotalAvailability` (`qoh_history`): Location-level aggregate supply

**⚠️ DO NOT USE**: Top-level aggregate fields from `qoh_history`:
- `QuantityAvailable` - Use `LocationDetails.QuantityAvailable` instead
- `QuantityOnHand` - Use `LocationDetails.QuantityOnHand` instead
- `MakeQuantity` - Not location-specific, avoid for location-based analysis
- `TotalAvailability` - Use `LocationDetails.TotalAvailability` instead

**✅ IMPORTANT: LocationDetails Field Type**
- In `qoh_history`, `LocationDetails` is a **nested type** in Elasticsearch
- **Nested aggregations work correctly** on `qoh_history.LocationDetails`
- Use nested aggregations for proper location-specific analysis: `"nested": {"path": "LocationDetails"}`
- Direct field access (`LocationDetails.Location.keyword`) also works but may flatten across array elements
- Example nested aggregation: `"nested": {"path": "LocationDetails"}` with inner aggregations on `LocationDetails.Location.keyword`
- **Note**: In `sales_backorders`, `LocationDetails` is **NOT nested** (it's a regular object/array field), so nested aggregations may not work the same way

---

## Index Field Summary

### sales_backorders
- PartNumber
- Location
- BackOrderDollarAmount
- OrderFillRate
- CustomerType
- QuantityBackOrdered
- SellPrice
- DateTimeInvoiced
- PurchaseOrderDetails.ExpectedArrivalDates
- PurchaseOrderDetails.ExpectedSupplierShipDates
- KitPartNumber
- LocationDetails.MissingComponents.PartNumber
- LocationDetails

### qoh_history
- PartNumber
- DateTimeUpdated
- LocationDetails.Location (REQUIRED - use for all location-specific analysis)
- LocationDetails.QuantityAvailable (REQUIRED - use instead of top-level QuantityAvailable)
- LocationDetails.QuantityOnHand (REQUIRED - use instead of top-level QuantityOnHand)
- LocationDetails.TotalAvailability (REQUIRED - use instead of top-level TotalAvailability)

**⚠️ DO NOT USE** (aggregate fields - not location-specific):
- QuantityAvailable (use LocationDetails.QuantityAvailable instead)
- QuantityOnHand (use LocationDetails.QuantityOnHand instead)
- MakeQuantity (not location-specific)
- TotalAvailability (use LocationDetails.TotalAvailability instead)

### sales_history
- PartNumber
- Date
- Location
- Quantity
- Type
- SKU

### part_receipts
- PartNumber
- PartLeadTime
- Supplier
- SupplierName
- DateReleased
- DateReceived
- QuantityOrdered
- QuantityReceived
- QuantityRemaining
- PONumber
- Location
- SupplierLeadTime
