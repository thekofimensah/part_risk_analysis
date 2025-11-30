# Dimension Field Catalog

Curated list of ELK fields that support the 5 risk scoring dimensions defined in `planing/Feasibility_Report_Parts_Risk_Scoring.txt`. Keep this file in sync with `data_exploration/scripts/index_catalog.py` and `data_exploration/elk_queries.md`.

## Dimension 1: Current Problem Severity
**Weight: 30-40% (highest priority)**  
**Status: FULLY SUPPORTED**

### Data Sources: `sales_backorders`, `qoh_history`

#### Core Metrics:
- **Active Backorder Count**: Number of active backorders per part
- **Backorder Dollar Value**: Total revenue at risk per part
- **Current Stockout Status**: Parts with zero or negative available inventory
- **Order Fill Rate**: Percentage of demand satisfied per order
- **Locations Affected**: Number of locations experiencing backorders

#### Fields from `sales_backorders`:
- `PartNumber`: Canonical identifier for grouping backorders by part
- `Location`: Shipping/fulfillment node experiencing the shortage
- `BackOrderDollarAmount`: Revenue at risk per backorder event (may be string or numeric)
- `OrderFillRate`: Percent of demand satisfied per order (low = high severity)
- `CustomerType`: Customer segment for prioritizing impact
- `QuantityBackOrdered`: Absolute units missing; core shortage magnitude
- `SellPrice`: Current selling price (used for value calculations)

#### Fields from `qoh_history`:
- `DateTimeUpdated`: Snapshot timestamp for current inventory positions
- `PartNumber`: Identifier shared with other indices
- `QuantityAvailable`: Sellable stock after holds (≤0 indicates stockout)
- `QuantityOnHand`: Total physical stock

---

## Dimension 2: Inventory Depletion Risk
**Weight: 20-25%**  
**Status: FULLY SUPPORTED**

### Data Sources: `qoh_history`, `sales_history`

#### Core Metrics:
- **Days of Supply Remaining**: Current inventory / average daily consumption
- **Inventory Trend**: Increasing/decreasing inventory over time
- **Consumption Velocity**: Average monthly consumption rate
- **Stockout Frequency**: Historical pattern of zero-inventory periods

#### Fields from `sales_history`:
- `Date`: Month-end timestamp for trending and seasonality detection
- `PartNumber`: Canonical identifier joining demand with inventory
- `Location`: Warehouse code to detect regional consumption shifts
- `Quantity`: Monthly quantity consumed; baseline demand signal
- `Type`: Customer channel (`Domestic`, `Canada`, `Kits`, etc.) to slice demand mix
- `SKU`: ERP-aligned identifier for downstream integrations

#### Fields from `qoh_history`:
- `DateTimeUpdated`: Snapshot timestamp for inventory trend analysis
- `PartNumber`: Identifier shared with other indices
- `QuantityAvailable`: Sellable stock after holds (for days of supply calculation)
- `QuantityOnHand`: Total physical stock (for trend analysis)

---

## Dimension 3: Supply Chain Risk
**Weight: 15-20%**  
**Status: FULLY SUPPORTED**

### Data Sources: `part_receipts`, `sales_backorders.PurchaseOrderDetails`

#### Core Metrics:
- **Lead Time**: Average lead time per part/supplier (longer = higher risk)
- **Lead Time Variance**: Variability in lead times (unreliable = higher risk)
- **Outstanding PO Coverage**: Purchase order quantity vs. demand
- **Days Until Next Arrival**: Time until next expected receipt
- **Supplier Reliability**: On-time delivery rate and performance

#### Fields from `part_receipts`:
- `PartNumber`: Identifier for grouping receipts by part
- `PartLeadTime`: Rolling average lead time per part-supplier pair (may be string or numeric)
- `Supplier`: Internal supplier code for benchmarking and reliability scoring
- `SupplierName`: Supplier name for reporting
- `DateReleased`: Purchase-order start date; lead-time baseline
- `DateReceived`: Actual receipt date to compute realized lead time
- `QuantityOrdered`: Ordered units; normalizes partial receipts
- `QuantityReceived`: Units received per event
- `QuantityRemaining`: Outstanding units still expected (for PO coverage)
- `PONumber`: Purchase-order identifier for auditing
- `Location`: Location-specific supply chain analysis
- `SupplierLeadTime`: Supplier-quoted lead time for expectation vs. reality checks

#### Fields from `sales_backorders`:
- `PurchaseOrderDetails.ExpectedArrivalDates`: Expected receipt dates for outstanding POs
- `PurchaseOrderDetails.ExpectedSupplierShipDates`: Supplier ship dates for planning

---

## Dimension 4: Cascading Impact Risk
**Weight: 15-20%**  
**Status: PARTIALLY SUPPORTED (requires BOM data reconstruction)**

### Data Sources: `sales_backorders.MissingComponents`, `sales_history` (Type: Kits)

#### Core Metrics:
- **Kit Component Status**: Missing components revealed via MissingComponents
- **Number of Kits Using This Part**: Count of kits that depend on this component
- **Component Stockout Impact**: Impact on kit buildability when part is missing

#### Fields from `sales_backorders`:
- `PartNumber`: Kit part number or component part number
- `KitPartNumber`: Boolean flag identifying kit demand dependent on component health
- `LocationDetails.MissingComponents.PartNumber`: Nested array of missing component part numbers
- `LocationDetails`: Nested object containing location-specific component status
- `Location`: Location where kit buildability is affected

#### Fields from `sales_history`:
- `PartNumber`: Kit part number (when Type = "Kits")
- `Type`: Customer channel; filter for `"Kits"` to identify kit consumption
- `Quantity`: Kit consumption quantity
- `Location`: Location where kits are consumed

**Note**: Full BOM structure not available. BOM relationships are inferred from:
- `MissingComponents` in backorders (shows which parts are needed for kits)
- `sales_history` with `Type: Kits` (shows kit consumption patterns)
- `KitPartNumber` flag (identifies kit parts)

---

## Dimension 5: Business Impact
**Weight: 10-15%**  
**Status: PARTIALLY SUPPORTED**

### Data Sources: `sales_backorders`, `sales_history`

#### Core Metrics:
- **Revenue at Risk**: Total backorder dollar value per part
- **Average Sell Price**: Current pricing indicator (high-value parts = higher impact)
- **Customer Segment Impact**: Revenue at risk by customer type (Domestic vs Export priority)
- **Consumption by Customer Type**: Historical consumption patterns by segment

#### Fields from `sales_backorders`:
- `PartNumber`: Identifier for grouping revenue impact by part
- `BackOrderDollarAmount`: Revenue at risk per backorder event (may be string or numeric)
- `SellPrice`: Current selling price (may be string or numeric)
- `CustomerType`: Customer segment for prioritizing business impact
- `Location`: Location-specific revenue impact

#### Fields from `sales_history`:
- `PartNumber`: Identifier for consumption analysis
- `Type`: Customer channel (`Domestic`, `Canada`, `Kits`, etc.) for segment analysis
- `Quantity`: Monthly consumption quantity (proxy for historical revenue)
- `Date`: Month-end timestamp for trend analysis
- `Location`: Location-specific consumption patterns

**Note**: Full revenue history not available. Using:
- `SellPrice` from backorders (current pricing)
- `BackOrderDollarAmount` (current revenue at risk)
- Consumption patterns from `sales_history` (proxy for historical revenue)

---

## Historical Backorder Reconstruction
**Status: INFERRED FROM AVAILABLE DATA**

### Overview
While `sales_backorders` only contains current point-in-time data, historical backorders can be reconstructed by combining `qoh_history` (inventory snapshots) with `sales_history` (demand signals). This enables trend analysis and historical backorder frequency metrics.

### Reconstruction Method:
1. **Identify Stockout Periods**: Use `qoh_history.QuantityAvailable <= 0` to find historical stockout periods
2. **Match with Demand**: Cross-reference stockout periods with `sales_history` to identify demand during shortages
3. **Calculate Backorder Quantities**: 
   - Negative `QuantityAvailable` directly indicates unmet demand (backorder quantity)
   - Match consumption (`sales_history.Quantity`) during stockout periods to estimate backorder magnitude
4. **Track Duration**: Calculate stockout duration by tracking consecutive periods where `QuantityAvailable <= 0`

### Data Sources: `qoh_history`, `sales_history`

#### Core Metrics:
- **Historical Backorder Frequency**: Number of historical stockout periods per part
- **Average Backorder Duration**: Mean duration of stockout periods
- **Historical Backorder Magnitude**: Estimated backorder quantities during stockout periods
- **Backorder Trend**: Increasing/decreasing frequency of historical backorders

#### Fields from `qoh_history`:
- `DateTimeUpdated`: Snapshot timestamp for identifying stockout periods and duration
- `PartNumber`: Identifier for grouping historical backorders by part
- `Location`: Location-specific historical backorder analysis
- `QuantityAvailable`: **Critical field** - negative values directly indicate backorder quantities (unmet demand)
- `QuantityOnHand`: Physical stock level during stockout periods
- `LocationDetails.QuantityAvailable`: Location-level backorder quantities

#### Fields from `sales_history`:
- `Date`: Month-end timestamp for matching demand with stockout periods
- `PartNumber`: Identifier for matching consumption with inventory positions
- `Location`: Location-specific demand during stockout periods
- `Quantity`: Monthly consumption quantity during stockout periods (estimates backorder demand)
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
- `MakeQuantity` (`qoh_history`): Internal build potential for kits
- `TotalAvailability` (`qoh_history`): Aggregate supply (on hand + make)
- `LocationDetails.Location` (`qoh_history`): Location code for imbalance detection
- `LocationDetails.QuantityOnHand` (`qoh_history`): Location-level stock counts
- `LocationDetails.QuantityAvailable` (`qoh_history`): Location-level sellable units

**⚠️ IMPORTANT: LocationDetails Field Type**
- In `qoh_history`, `LocationDetails` is a **regular array field**, NOT mapped as a nested type in Elasticsearch
- **DO NOT use nested aggregations** on `qoh_history.LocationDetails` - they will return 0 documents
- Use `terms` aggregation directly on `LocationDetails.Location.keyword` instead
- Example: `"terms": {"field": "LocationDetails.Location.keyword"}` works, but `"nested": {"path": "LocationDetails"}` returns empty results
- This differs from `sales_backorders.LocationDetails` which may support nested aggregations (verify before using)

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
- QuantityAvailable                 (useless aggregate)
- QuantityOnHand                    (useless aggregate)
- LocationDetails.Location
- LocationDetails.QuantityAvailable
- LocationDetails.QuantityOnHand
- LocationDetails.TotalAvailability
- MakeQuantity                      (useless aggregate)
- TotalAvailability                 (useless aggregate)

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
