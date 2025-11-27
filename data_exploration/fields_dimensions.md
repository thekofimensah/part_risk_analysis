# Dimension Field Catalog

Curated list of ELK fields that support the first wave of scoring dimensions. Keep this file in sync with `data_exploration/scripts/index_catalog.py`.

## Demand (sales_history)
- `Date`: Month-end timestamp for trending and seasonality detection.
- `PartNumber`: Canonical identifier joining demand with inventory and supply.
- `Location`: Warehouse code to detect regional consumption shifts.
- `Quantity`: Monthly quantity consumed; baseline demand signal.
- `SKU`: ERP-aligned identifier for downstream integrations.
- `Type`: Customer channel (`Domestic`, `Canada`, `Kits`, etc.) to slice demand mix.

## Customer Mix (sales_history & sales_backorders)
- `Type`: Channel breakdown on historical consumption.
- `CustomerType`: Customer segment tied to active backorders.

## Backorder Exposure (sales_backorders)
- `DateTimeInvoiced`: Timestamp anchor for availability-over-time analysis.
- `PartNumber`: Affected part; links to demand and inventory.
- `Location`: Shipping/fulfillment node experiencing the shortage.
- `Region`: Sales region metadata for geo clustering.
- `QuantityBackOrdered`: Absolute units missing; core shortage magnitude.
- `BackOrderDollarAmount`: Revenue at risk per event.

## Fulfillment Friction (sales_backorders)
- `OrderFillRate`: Percent of demand satisfied per order.
- `OrderSource`: Intake channel (Web, EDI, Manual, Transfer) to isolate process-driven issues.
- `KitPartNumber`: Boolean flag identifying kit demand dependent on component health.

## Supply Performance (part_receipts)
- `DateReleased`: Purchase-order start date; lead-time baseline.
- `DateReceived`: Actual receipt date to compute realized lead time.
- `PartLeadTime`: Rolling average lead time per part-supplier pair.
- `Supplier`: Internal supplier code for benchmarking.
- `SupplierLeadTime`: Supplier-quoted lead time for expectation vs. reality checks.
- `PONumber`: Purchase-order identifier for auditing.
- `QuantityOrdered`: Ordered units; normalizes partial receipts.
- `QuantityReceived`: Units received per event.
- `QuantityRemaining`: Outstanding units still expected.

## Inventory Health (qoh_history)
- `DateTimeUpdated`: Snapshot timestamp for inventory positions.
- `PartNumber`: Identifier shared with other indices.
- `QuantityOnHand`: Total physical stock.
- `QuantityAvailable`: Sellable stock after holds.
- `MakeQuantity`: Internal build potential for kits.
- `TotalAvailability`: Aggregate supply (on hand + make).
- `LocationDetails.Location`: Nested location code for imbalance detection.
- `LocationDetails.QuantityOnHand`: Location-level stock counts.
- `LocationDetails.QuantityAvailable`: Location-level sellable units.

