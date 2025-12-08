"""Time to stockout dimension: calculates when part will run out of stock per location."""

import logging
from dataclasses import dataclass
from typing import List

from src.config import LOGGER

LOGGER = logging.getLogger(__name__)


@dataclass
class TimeToStockoutRecord:
    """Record of time to stockout for a part at a location."""

    part_number: str
    location: str
    quantity_available: int
    daily_consumption: float
    days_to_stockout: float | None  # None if consumption is 0 or negative


def calculate_time_to_stockout(
    inventory_docs: List[dict],
    consumption_velocity_records: List[dict],
) -> List[TimeToStockoutRecord]:
    """Calculate time to stockout per part per location.

    Args:
        inventory_docs: List of inventory documents from qoh_history.
        consumption_velocity_records: List of consumption velocity records (from consumption_velocity dimension).

    Returns:
        List of TimeToStockoutRecord objects with days until stockout.
    """
    # Create lookup for consumption rates
    consumption_lookup: dict[str, float] = {}
    for cv_record in consumption_velocity_records:
        key = f"{cv_record['part_number']}|{cv_record['location']}"
        # Convert monthly to daily (approximate: 30 days per month)
        daily = cv_record["avg_monthly_consumption"] / 30.0
        consumption_lookup[key] = daily

    records: List[TimeToStockoutRecord] = []

    for doc in inventory_docs:
        part_number = doc.get("PartNumber", "")
        location_details = doc.get("LocationDetails", [])

        if not location_details:
            continue

        for location_detail in location_details:
            location = location_detail.get("Location", "")
            quantity_available = location_detail.get("QuantityAvailable", 0)

            if not part_number or not location:
                continue

            key = f"{part_number}|{location}"
            daily_consumption = consumption_lookup.get(key, 0.0)

            # Calculate days to stockout
            if daily_consumption > 0:
                days_to_stockout = quantity_available / daily_consumption
            else:
                days_to_stockout = None  # No consumption, won't stockout

            records.append(
                TimeToStockoutRecord(
                    part_number=part_number,
                    location=location,
                    quantity_available=quantity_available,
                    daily_consumption=daily_consumption,
                    days_to_stockout=days_to_stockout,
                )
            )

    LOGGER.info("Calculated time to stockout for %d part-location combinations", len(records))
    return records

