This doc is intended to help understand the data that is in given elasticsearch indices in case of a future person wanting to use that data for analysis.

<br>

## sales\_history

### Purpose

Tracks monthly consumption of parts by location. This index shows the actual number of pieces consumed each month, which differs from `salesdetailhistory` that only documents what was sold. Use this index to understand consumption patterns and movement across all locations.

### Sample Document

```
{
  "_index": "sales_history",
  "_version": 1,
  "_source": {
    "Date": "2025-10-31",
    "Description": "OIL COOLER",
    "Location": "W7",
    "PartNumber": "CUP14214",
    "Quantity": 9,
    "SKU": "13214",
    "Type": "Domestic"
  }
}

```

**Date:** The last day of the month when the quantity was consumed.

**Description:** Part description.

**Location:** Warehouse location code where the consumption occurred.

**PartNumber:** Part number identifier.

**Quantity:** Number of pieces consumed during that month.

**SKU:** Stock keeping unit number.

**Type:** Category of consumption. Valid values:

- **All** - Total movement for all types in that location
- **Belgium** - Quantities sold to suppliers (legacy naming from company history)
- **Canada** - Sold from Canada location (W4) to Canadian customers
- **Domestic** - Quantities sold to domestic customers
- **HuaPAI** - Quantities sold by China location (internal sales only, can be ignored for most analysis)
- **International** - Quantities sold to international customers
- **Kits** - Quantities consumed in kit building (not captured in salesdetailhistory)
- **Manufacturing** - Quantities sold to PAI Manufacturing
- **Other** - Any other coded transactions

---

## sales\_backorders

### Purpose

Captures parts that could not be shipped to customers on the invoice date. This index provides a snapshot of backorder situations including current inventory levels, missing kit components, and purchase order status. Records are added at the time of invoicing to ensure accurate inventory quantities are captured.

### Assumptions

- Data represents backorders from today's sales, we do not have historical data
- Inventory quantities reflect levels at time of invoice
- The `PartStocked` field Indicates whether this component is normally stocked at this location. Not all components are stocked at every location. When PartStocked is false, the location cannot be expected to build kits requiring that component. Components not stocked are typically slower-moving parts used in less popular kits. This field helps identify two key situations: (1) locations that shouldn't be expected to fulfill kit orders due to unstocked components, and (2) locations that normally stock a component but are currently out of stock.

### Sample Document

```
{
  "_index": "sales_backorders",
  "_source": {
    "BackOrderDollarAmount": "457.78",
    "CustomerType": "Domestic",
    "DateTimeInvoiced": "2025-11-19T19:29:44",
    "DateTimeReceived": "2025-11-19T16:25:36",
    "DateTimeReleased": "2025-11-19T16:33:24",
    "Description": "CYLINDER KIT",
    "DropshipCity": "WAILUKU",
    "DropshipID": "158033",
    "DropshipName": "DHX DEPENDABLE HAWAIIAN EXPRESS  - MAUI",
    "DropshipState": "HI",
    "InvoiceNumber": "3321020",
    "KitPartNumber": true,
    "LineNumber": "4",
    "Location": "W6",
    "LocationDetails": [...],
    "OrderFillRate": 0.977273,
    "OrderNumber": "663266",
    "OrderSource": "Manual",
    "PartNumber": "12412",
    "PurchaseOrderDetails": [...],
    "QuantityBackOrdered": 1,
    "QuantityOrdered": 1,
    "QuantityShipped": 0,
    "SellPrice": "457.78",
    "SKU": "10112307"
  }
}

```

### Field Definitions

**BackOrderDollarAmount:** Total value of backordered quantity (QuantityBackOrdered × SellPrice). Stored as text type (may contain numeric values requiring parsing).

**BilltoAccount:** Customer account number for billing.

**BilltoAccountName:** Name associated with the billing account.

**CustomerType:** Type of customer. Valid values: Domestic, Export, Canada, Mexico.

**DateTimeInvoiced:** Date and time the order was finalized.

**DateTimeReceived:** Date and time the order was received from the customer.

**DateTimeReleased:** Date and time the order was released to the warehouse for fulfillment.

**Description:** Part description.

**DropshipCity:**\* City where the order was drop shipped.

**DropshipID:**\* Internal identifier for the drop ship address.

**DropshipName:**\* Business name where the order was drop shipped.

**DropshipState:**\* State where the order was drop shipped.

**InvoiceNumber:** Invoice number for the order.

**KitPartNumber:** Indicates if the part is a kit that is built internally (not purchased from supplier).

**LineNumber:** Line number for this part on the order.

**Location:** Location code that processed and shipped the order.

**LocationDetails:** Array of inventory information for the part across all locations. Each element represents one location's inventory snapshot (see LocationDetails section below).

**OrderFillRate:** Percentage of the order fulfilled in this shipment, expressed as a decimal (0.50 = 50%). Stored as float type.

**OrderNumber:** Sales order number. Note: Order numbers can repeat over time if orders are partially shipped. Order numbers are unique by location only, so the same order number may appear for different locations with different customers.

**OrderSource:** How the order was received. Valid values:

- **Web** - Received through website
- **EDI** - Electronic Data Interchange
- **Manual** - Manually entered by customer service representative
- **Transfer** - Order transferred from another location for fulfillment

**PartNumber:** Part number that could not be shipped.

**PurchaseOrderDetails:** Array of current open purchase orders for the backordered part (see PurchaseOrderDetails section below).

**QuantityBackOrdered:** Number of pieces that could not be filled/shipped.

**QuantityOrdered:** Number of pieces the customer ordered.

**QuantityShipped:** Number of pieces that were shipped.

**Region:** Sales region code.

**RegionName:** Name of the sales region.

**SellPrice:** Selling price per unit. Stored as text type (may contain numeric values requiring parsing).

**ShiptoAccount:** Customer account number that placed the order (may be same as BilltoAccount).

**ShiptoAccountName:** Name of the customer placing the order.

**SKU:** Stock keeping unit number.

### LocationDetails (Array Fields)

Each element in the LocationDetails array represents inventory information for one specific location.

**KitBuildQuantity:**\* Number of complete kits the location could have built at the time of invoice.

**Location:** Location code for the inventory information.

**LocationName:**\* Descriptive name for the location code.

**MainWarehouseQuantity:**\* Quantity in the warehouse that can ship immediately. Only W1/ATL will differ from QuantityOnHand due to multiple buildings. Other locations have single buildings, so this matches QuantityOnHand. For W1/ATL, the difference between QuantityOnHand and MainWarehouseQuantity indicates pieces in other buildings that cannot ship immediately.

**MissingComponents:** Array of part numbers that this specific location does not have available to build a kit. Empty if KitPartNumber is false or if sufficient components exist at this location (see MissingComponents section below).

**QuantityOnHand:** Total quantity on hand at this location across all buildings.

**QuantityAvailable:**\* Quantity available for sale at this location. Can be lower than QuantityOnHand due to parts already picked/packed but not finalized, or parts held for kits. Can be negative when demand exceeds on-hand quantity.

**QuantityOnOrder:** Quantity on order from suppliers or other locations for this location.

### MissingComponents (Nested Array Fields)

Each element in the MissingComponents array (nested within LocationDetails) represents one component part that is missing at that specific location.

**PartForSale:**\* Indicates whether this component can be sold individually as a standalone part.

**PartNumber:** Part number of the missing component.

**PartStocked:**\* Indicates whether this component is normally stocked at this location. If false, the location may not be expected to build kits requiring this component.

**QuantityOnOrder:** Quantity of this component on order for this location.

### PurchaseOrderDetails (Array Fields)

**DateReleased:** Date the purchase order was released to the supplier.

**ExpectedArrivalDates:**\* Array of dates and quantities indicating when the order is expected to arrive.

**ExpectedSupplierShipDates:**\* Array of dates and quantities indicating when the supplier expects to ship.

**Location:** Location code that owns the purchase order.

**PONumber:** Purchase order number.

**Supplier:** Internal supplier code.

**SupplierName:** Name of the supplier.

---

## part\_receipts

### Purpose

Tracks inventory received from suppliers. Use this index to understand lead times for parts and evaluate supplier performance.

### Assumptions

- **Unique identifier**: PO + PartNumber (one PO can contain multiple parts, one part can appear on multiple POs)
- **PartLeadTime**: Recalculated nightly as the average of the last 3 receipts from the current supplier, looking back up to 3 years. Stored as numeric type (long). May or may not be reliable
- Lead time measures days between order release and receipt

### Sample Document

```
{
  "_index": "part_receipts",
  "_version": 1,
  "_source": {
    "DateReceived": "2025-11-06",
    "DateReleased": "2025-11-07",
    "DaysSinceFirstReceipt": 0,
    "Description": "RECTANGULAR SEALING RING",
    "Location": "X1",
    "PartLeadTime": "18",
    "PartNumber": "CUP12123341",
    "PONumber": "1235591A",
    "POType": "Domestic",
    "PreviousQuantityReceived": 0,
    "QuantityOrdered": 900,
    "QuantityReceived": 900,
    "QuantityRemaining": 0,
    "PreviousReceiptCount": 0,
    "SKU": "12133341",
    "Supplier": "222",
    "SupplierName": "ELASTOTECH SOUTHWEST INC.",
    "SupplierLeadTime": ""
  }
}

```

### Field Definitions

**DateReceived:** Date the parts were received.

**DateReleased:** Date the purchase order was released to the supplier.

**DaysSinceFirstReceipt:**\* Number of days since the first receipt on this purchase order.

**Description:** Part description.

**Location:** Receiving location code.

**PartLeadTime:**\* Average lead time in days for this part from this supplier, based on the last 3 receipts (up to 3 years back). Automatically recalculated nightly. Stored as numeric type (long).

**PartNumber:** Part number received.

**PONumber:** Purchase order number.

**POType:**\* Type of purchase order (e.g., Domestic, International).

**PreviousQuantityReceived:**\* Quantity received in previous receipts for this PO line item.

**QuantityOrdered:** Total quantity ordered on this purchase order.

**QuantityReceived:** Quantity received in this receipt.

**QuantityRemaining:**\* Quantity still outstanding on this purchase order.

**PreviousReceiptCount:**\* Number of previous receipts for this PO line item.

**SKU:** Stock keeping unit number.

**Supplier:** Internal supplier code.

**SupplierName:** Supplier name.

**SupplierLeadTime:**\* Lead time provided by the supplier (may be empty). Stored as numeric type (long).

---

## qoh\_history

### Purpose

Tracks inventory levels for each part at each location since August 2025. Use this index to assess inventory levels relative to consumption and purchase orders.

### Assumptions

- Only includes parts available for sale (excludes parts used exclusively in kits or other non-saleable items)
- Provides point-in-time snapshots of inventory positions

### Sample Document

```
{
  "_index": "qoh_history",
  "_version": 1,
  "_source": {
    "DateTimeUpdated": "2025-11-19T23:11:46",
    "PartNumber": "123123",
    "SKU": "124124",
    "Description": "SHIFTER VALVE",
    "QuantityOnHand": 20,
    "QuantityAvailable": 20,
    "MakeQuantity": 0,
    "TotalAvailability": 20

```

### Field Definitions

**DateTimeUpdated:** Date and time when the inventory levels were recorded.

**PartNumber:** Part number identifier.

**SKU:** Stock keeping unit number.

**Description:** Part description.

**QuantityOnHand:** Total quantity on hand across all locations.

**QuantityAvailable:** Total quantity available for sale across all locations.

**MakeQuantity:**\* Quantity that can be manufactured or built (for kit components).

**TotalAvailability:**\* Total availability combining on-hand, available, and make quantities.

**LocationDetails:** Array of inventory details broken down by location (see LocationDetails section below).

**✅ Elasticsearch Mapping Note**: `LocationDetails` is stored as a **nested type** in Elasticsearch. This means:
- Nested aggregations **will work correctly**: `"nested": {"path": "LocationDetails"}`
- Use nested aggregations for proper location-specific analysis
- Direct field access also works: `LocationDetails.Location.keyword`, `LocationDetails.QuantityAvailable`, etc.
- `BinLocations` within `LocationDetails` is also nested

### LocationDetails (Array Fields)

**Location:** Location code.

**Description:** Location name.

**QuantityOnHand:** Total quantity at this location.

**QuantityAvailable:** Quantity available for sale at this location.

**MakeQuantity:**\* Quantity that can be manufactured or built at this location.

**TotalAvailability:**\* Total availability for this location.

**BinLocations:** Array of bin locations where the part is stored (see BinLocations section below).

### BinLocations (Array Fields)

**Bin:**\* Bin identifier where parts are physically stored.

**Quantity:** Number of pieces stored in this bin.
