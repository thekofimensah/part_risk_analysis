"""Curated catalog of ELK fields that drive parts-risk dimensions."""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Dict, List

LOGGER = logging.getLogger(__name__)
if not LOGGER.handlers:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s - %(message)s",
    )


@dataclass(frozen=True)
class FieldDefinition:
    """Metadata for a single Elasticsearch field."""

    name: str
    source_index: str
    field_type: str
    dimension: str
    description: str


@dataclass
class IndexCatalog:
    """Grouping of fields that belong to an Elasticsearch index."""

    index_name: str
    fields: List[FieldDefinition] = field(default_factory=list)

    def dimension_fields(self, dimension: str) -> List[FieldDefinition]:
        """Return all fields in the index that roll up to a given dimension."""
        return [field for field in self.fields if field.dimension == dimension]


def build_index_catalog() -> Dict[str, IndexCatalog]:
    """Instantiate the catalog covering the high-value indices."""
    sales_history_fields = [
        FieldDefinition(
            name="Date",
            source_index="sales_history",
            field_type="date",
            dimension="Demand",
            description="Month-end timestamp used for consumption trending and seasonality.",
        ),
        FieldDefinition(
            name="PartNumber",
            source_index="sales_history",
            field_type="keyword",
            dimension="Demand",
            description="Primary part identifier to link demand with inventory and supply.",
        ),
        FieldDefinition(
            name="Location",
            source_index="sales_history",
            field_type="keyword",
            dimension="Demand",
            description="Warehouse/location that fulfilled consumption, aligns with stocking strategies.",
        ),
        FieldDefinition(
            name="Quantity",
            source_index="sales_history",
            field_type="long",
            dimension="Demand",
            description="Monthly pieces consumed; core signal for demand magnitude.",
        ),
        FieldDefinition(
            name="Type",
            source_index="sales_history",
            field_type="keyword",
            dimension="CustomerMix",
            description="Customer channel (Domestic, Canada, Kits, etc.) for mix analysis.",
        ),
        FieldDefinition(
            name="SKU",
            source_index="sales_history",
            field_type="keyword",
            dimension="Demand",
            description="Alternate identifier matching ERP and planning systems.",
        ),
    ]

    sales_backorders_fields = [
        FieldDefinition(
            name="DateTimeInvoiced",
            source_index="sales_backorders",
            field_type="date",
            dimension="BackorderExposure",
            description="Timestamp anchor for backorder creation; fuels availability-over-time checks.",
        ),
        FieldDefinition(
            name="PartNumber",
            source_index="sales_backorders",
            field_type="keyword",
            dimension="BackorderExposure",
            description="Part tied to the backorder; needed for join against demand and inventory.",
        ),
        FieldDefinition(
            name="Location",
            source_index="sales_backorders",
            field_type="keyword",
            dimension="BackorderExposure",
            description="Shipping location to study localized constraints.",
        ),
        FieldDefinition(
            name="QuantityBackOrdered",
            source_index="sales_backorders",
            field_type="long",
            dimension="BackorderExposure",
            description="Absolute units missing at invoice time.",
        ),
        FieldDefinition(
            name="BackOrderDollarAmount",
            source_index="sales_backorders",
            field_type="text",
            dimension="FinancialImpact",
            description="Revenue at risk used to prioritize parts with biggest dollar exposure. Stored as text (may contain numeric values requiring parsing).",
        ),
        FieldDefinition(
            name="OrderFillRate",
            source_index="sales_backorders",
            field_type="float",
            dimension="FulfillmentFriction",
            description="Percent of the order filled; low values flag systemic issues.",
        ),
        FieldDefinition(
            name="CustomerType",
            source_index="sales_backorders",
            field_type="keyword",
            dimension="CustomerMix",
            description="Customer segment to ensure KPIs per channel.",
        ),
        FieldDefinition(
            name="OrderSource",
            source_index="sales_backorders",
            field_type="keyword",
            dimension="FulfillmentFriction",
            description="How the order entered the system; useful for diagnosing process gaps.",
        ),
        FieldDefinition(
            name="Region",
            source_index="sales_backorders",
            field_type="keyword",
            dimension="BackorderExposure",
            description="Sales region code for geo slicing.",
        ),
        FieldDefinition(
            name="KitPartNumber",
            source_index="sales_backorders",
            field_type="boolean",
            dimension="FulfillmentFriction",
            description="Flags kit demand that depends on component availability.",
        ),
    ]

    part_receipts_fields = [
        FieldDefinition(
            name="DateReleased",
            source_index="part_receipts",
            field_type="date",
            dimension="SupplyPerformance",
            description="PO release date; start of lead-time clock.",
        ),
        FieldDefinition(
            name="DateReceived",
            source_index="part_receipts",
            field_type="date",
            dimension="SupplyPerformance",
            description="Receipt date for calculating realized lead times.",
        ),
        FieldDefinition(
            name="PartLeadTime",
            source_index="part_receipts",
            field_type="long",
            dimension="SupplyPerformance",
            description="Rolling average lead time per part-supplier pair. Numeric type (long).",
        ),
        FieldDefinition(
            name="Supplier",
            source_index="part_receipts",
            field_type="keyword",
            dimension="SupplyPerformance",
            description="Supplier code for aggregation and benchmarking.",
        ),
        FieldDefinition(
            name="SupplierLeadTime",
            source_index="part_receipts",
            field_type="long",
            dimension="SupplyPerformance",
            description="Supplier-provided lead time; compare against realized performance. Numeric type (long), may be empty.",
        ),
        FieldDefinition(
            name="PONumber",
            source_index="part_receipts",
            field_type="keyword",
            dimension="SupplyPerformance",
            description="Identifier to connect receipts to purchasing workflow.",
        ),
        FieldDefinition(
            name="QuantityOrdered",
            source_index="part_receipts",
            field_type="long",
            dimension="SupplyPerformance",
            description="Ordered units for scale normalization.",
        ),
        FieldDefinition(
            name="QuantityReceived",
            source_index="part_receipts",
            field_type="long",
            dimension="SupplyPerformance",
            description="Units received; used for receipt completeness.",
        ),
        FieldDefinition(
            name="QuantityRemaining",
            source_index="part_receipts",
            field_type="long",
            dimension="SupplyPerformance",
            description="Outstanding units to surface partially fulfilled orders.",
        ),
    ]

    qoh_history_fields = [
        FieldDefinition(
            name="DateTimeUpdated",
            source_index="qoh_history",
            field_type="date",
            dimension="InventoryHealth",
            description="Snapshot timestamp for on-hand visibility.",
        ),
        FieldDefinition(
            name="PartNumber",
            source_index="qoh_history",
            field_type="keyword",
            dimension="InventoryHealth",
            description="Part identifier aligning inventory with demand and supply.",
        ),
        FieldDefinition(
            name="QuantityOnHand",
            source_index="qoh_history",
            field_type="long",
            dimension="InventoryHealth",
            description="Current stock count; compares vs. demand/backorders.",
        ),
        FieldDefinition(
            name="QuantityAvailable",
            source_index="qoh_history",
            field_type="long",
            dimension="InventoryHealth",
            description="Sellable units after reservations; drives availability risk.",
        ),
        FieldDefinition(
            name="MakeQuantity",
            source_index="qoh_history",
            field_type="long",
            dimension="InventoryHealth",
            description="Internal build potential for kits or assemblies.",
        ),
        FieldDefinition(
            name="TotalAvailability",
            source_index="qoh_history",
            field_type="long",
            dimension="InventoryHealth",
            description="Aggregated availability metric to benchmark against demand.",
        ),
        FieldDefinition(
            name="LocationDetails.Location",
            source_index="qoh_history",
            field_type="keyword",
            dimension="InventoryHealth",
            description="Nested field for location-level positioning.",
        ),
        FieldDefinition(
            name="LocationDetails.QuantityOnHand",
            source_index="qoh_history",
            field_type="long",
            dimension="InventoryHealth",
            description="Nested stock counts enabling imbalance detection.",
        ),
        FieldDefinition(
            name="LocationDetails.QuantityAvailable",
            source_index="qoh_history",
            field_type="long",
            dimension="InventoryHealth",
            description="Nested availability for more granular constraint checks.",
        ),
    ]

    catalog = {
        "sales_history": IndexCatalog(index_name="sales_history", fields=sales_history_fields),
        "sales_backorders": IndexCatalog(index_name="sales_backorders", fields=sales_backorders_fields),
        "part_receipts": IndexCatalog(index_name="part_receipts", fields=part_receipts_fields),
        "qoh_history": IndexCatalog(index_name="qoh_history", fields=qoh_history_fields),
    }
    LOGGER.debug("Index catalog built for indices: %s", list(catalog))
    return catalog


def list_all_dimensions(catalog: Dict[str, IndexCatalog]) -> List[str]:
    """Return a sorted list of unique dimensions represented in the catalog."""
    dimension_names = {
        field.dimension for index_catalog in catalog.values() for field in index_catalog.fields
    }
    sorted_dimensions = sorted(dimension_names)
    LOGGER.debug("Discovered dimensions: %s", sorted_dimensions)
    return sorted_dimensions


def flatten_fields(catalog: Dict[str, IndexCatalog]) -> List[FieldDefinition]:
    """Return a flat list of all field definitions across every index."""
    flattened: List[FieldDefinition] = []
    for index_catalog in catalog.values():
        flattened.extend(index_catalog.fields)
    LOGGER.debug("Flattened %d fields from %d indices", len(flattened), len(catalog))
    return flattened

