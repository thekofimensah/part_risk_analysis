"""Location priority dimension: priority score based on backorder dollar value, customer type, and fill rate."""

import logging
from dataclasses import dataclass
from typing import List

from src.config import LOGGER

LOGGER = logging.getLogger(__name__)


@dataclass
class LocationPriorityRecord:
    """Record of location priority for a part."""

    part_number: str
    location: str
    priority_score: float
    backorder_dollar_value: float
    customer_type_priority: float
    fill_rate_impact: float


def calculate_location_priority(
    backorder_docs: List[dict],
    stockout_records: List[dict],
) -> List[LocationPriorityRecord]:
    """Calculate location priority per part per location.

    Args:
        backorder_docs: List of backorder documents from sales_backorders.
        stockout_records: List of stockout records (from parts_out_of_stock dimension).

    Returns:
        List of LocationPriorityRecord objects with priority scores.
    """
    from collections import defaultdict

    # Customer type priority weights
    CUSTOMER_PRIORITY = {
        "Export": 1.0,
        "Domestic": 0.8,
        "Canada": 0.7,
        "Mexico": 0.7,
    }

    # Aggregate backorder data by part and location
    location_data: dict[str, dict] = defaultdict(
        lambda: {
            "backorder_dollar_value": 0.0,
            "customer_types": [],
            "fill_rates": [],
            "quantities": [],
        }
    )

    for doc in backorder_docs:
        part_number = doc.get("PartNumber", "")
        location = doc.get("Location", "")
        backorder_amount_str = doc.get("BackOrderDollarAmount", "0")
        customer_type = doc.get("CustomerType", "")
        fill_rate = doc.get("OrderFillRate", 1.0)
        quantity = doc.get("QuantityBackOrdered", 0)

        if not part_number or not location:
            continue

        key = f"{part_number}|{location}"

        # Parse dollar amount (may be stored as text)
        try:
            backorder_amount = float(backorder_amount_str.replace(",", "").replace("$", ""))
        except (ValueError, AttributeError):
            backorder_amount = 0.0

        location_data[key]["backorder_dollar_value"] += backorder_amount
        if customer_type:
            location_data[key]["customer_types"].append(customer_type)
        location_data[key]["fill_rates"].append(fill_rate)
        location_data[key]["quantities"].append(quantity)

    # Add stockout context
    stockout_locations = set()
    for stockout in stockout_records:
        key = f"{stockout['part_number']}|{stockout['location']}"
        stockout_locations.add(key)

    records: List[LocationPriorityRecord] = []

    for key, data in location_data.items():
        part_number, location = key.split("|", 1)

        # Calculate customer type priority (average of customer priorities)
        customer_priorities = [
            CUSTOMER_PRIORITY.get(ct, 0.5) for ct in data["customer_types"]
        ]
        customer_type_priority = (
            sum(customer_priorities) / len(customer_priorities)
            if customer_priorities
            else 0.5
        )

        # Fill rate impact (lower fill rate = higher impact)
        avg_fill_rate = (
            sum(data["fill_rates"]) / len(data["fill_rates"])
            if data["fill_rates"]
            else 1.0
        )
        fill_rate_impact = 1.0 - avg_fill_rate  # Inverse: low fill rate = high impact

        # Stockout bonus (locations with stockouts get higher priority)
        stockout_bonus = 0.2 if key in stockout_locations else 0.0

        # Priority score: weighted combination
        # Normalize dollar value (assume max $100k for normalization)
        dollar_normalized = min(data["backorder_dollar_value"] / 100000.0, 1.0)

        priority_score = (
            dollar_normalized * 0.4
            + customer_type_priority * 0.3
            + fill_rate_impact * 0.2
            + stockout_bonus * 0.1
        )

        records.append(
            LocationPriorityRecord(
                part_number=part_number,
                location=location,
                priority_score=priority_score,
                backorder_dollar_value=data["backorder_dollar_value"],
                customer_type_priority=customer_type_priority,
                fill_rate_impact=fill_rate_impact,
            )
        )

    LOGGER.info("Calculated location priority for %d part-location combinations", len(records))
    return records

