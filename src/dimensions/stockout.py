"""Stockout dimension: parts that are out of stock right now."""

import logging
from dataclasses import dataclass
from typing import List

from src.config import LOGGER

LOGGER = logging.getLogger(__name__)


@dataclass
class StockoutRecord:
    """Record of a part that is out of stock at a location."""

    part_number: str
    location: str
    quantity_available: int
    quantity_on_hand: int
    description: str
    sku: str
    datetime_updated: str


def calculate_stockouts(inventory_docs: List[dict]) -> List[StockoutRecord]:
    """Calculate which parts are out of stock right now.

    A part is considered out of stock if QuantityAvailable <= 0 at any location.

    Args:
        inventory_docs: List of inventory documents from qoh_history index.

    Returns:
        List of StockoutRecord objects for parts that are out of stock.
    """
    stockouts: List[StockoutRecord] = []

    for doc in inventory_docs:
        part_number = doc.get("PartNumber", "")
        description = doc.get("Description", "")
        sku = doc.get("SKU", "")
        datetime_updated = doc.get("DateTimeUpdated", "")

        location_details = doc.get("LocationDetails", [])
        if not location_details:
            # Check top-level fields if LocationDetails is missing
            quantity_available = doc.get("QuantityAvailable", 0)
            quantity_on_hand = doc.get("QuantityOnHand", 0)
            if quantity_available <= 0:
                stockouts.append(
                    StockoutRecord(
                        part_number=part_number,
                        location="UNKNOWN",
                        quantity_available=quantity_available,
                        quantity_on_hand=quantity_on_hand,
                        description=description,
                        sku=sku,
                        datetime_updated=datetime_updated,
                    )
                )
            continue

        # Process location-specific details
        for location_detail in location_details:
            location = location_detail.get("Location", "UNKNOWN")
            quantity_available = location_detail.get("QuantityAvailable", 0)
            quantity_on_hand = location_detail.get("QuantityOnHand", 0)

            if quantity_available <= 0:
                stockouts.append(
                    StockoutRecord(
                        part_number=part_number,
                        location=location,
                        quantity_available=quantity_available,
                        quantity_on_hand=quantity_on_hand,
                        description=description,
                        sku=sku,
                        datetime_updated=datetime_updated,
                    )
                )

    LOGGER.info("Identified %d stockout records across %d parts", len(stockouts), len(inventory_docs))
    return stockouts

