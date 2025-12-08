"""Expected arrival coverage dimension: will expected PO arrivals cover demand between now and arrival?"""

import logging
from dataclasses import dataclass
from datetime import datetime
from typing import List

from src.config import LOGGER

LOGGER = logging.getLogger(__name__)


@dataclass
class ExpectedArrivalCoverageRecord:
    """Record of expected arrival coverage for a part at a location."""

    part_number: str
    location: str
    will_cover_demand: bool
    days_until_arrival: float | None
    arrival_quantity: int
    consumption_until_arrival: float
    coverage_ratio: float


def calculate_expected_arrival_coverage(
    time_to_stockout_records: List[dict],
    backorder_docs: List[dict],
    consumption_velocity_records: List[dict],
) -> List[ExpectedArrivalCoverageRecord]:
    """Calculate expected arrival coverage per part per location.

    Args:
        time_to_stockout_records: List of time to stockout records.
        backorder_docs: List of backorder documents (for expected arrival dates).
        consumption_velocity_records: List of consumption velocity records.

    Returns:
        List of ExpectedArrivalCoverageRecord objects with coverage analysis.
    """
    from collections import defaultdict

    # Create consumption lookup
    consumption_lookup: dict[str, float] = {}
    for cv_record in consumption_velocity_records:
        key = f"{cv_record['part_number']}|{cv_record['location']}"
        daily = cv_record["avg_monthly_consumption"] / 30.0
        consumption_lookup[key] = daily

    # Get expected arrival dates from backorders
    arrival_data: dict[str, dict] = {}
    today = datetime.now()

    for doc in backorder_docs:
        part_number = doc.get("PartNumber", "")
        po_details = doc.get("PurchaseOrderDetails", [])
        if not isinstance(po_details, list):
            continue

        for po_detail in po_details:
            po_location = po_detail.get("Location", "")
            expected_arrivals = po_detail.get("ExpectedArrivalDates", {})
            if isinstance(expected_arrivals, dict):
                arrival_date_str = expected_arrivals.get("ExpectedArrivalDate", "")
                arrival_qty_str = expected_arrivals.get("ExpectedArrivalQty", "0")

                if part_number and po_location and arrival_date_str:
                    key = f"{part_number}|{po_location}"
                    try:
                        arrival_date = datetime.fromisoformat(arrival_date_str.replace("Z", "+00:00"))
                        days_until = (arrival_date - today).days
                        try:
                            arrival_qty = int(float(arrival_qty_str.replace(",", "")))
                        except (ValueError, AttributeError):
                            arrival_qty = 0

                        # Keep earliest arrival per location
                        if key not in arrival_data or days_until < arrival_data[key]["days"]:
                            arrival_data[key] = {"days": days_until, "quantity": arrival_qty}
                    except (ValueError, AttributeError):
                        pass

    records: List[ExpectedArrivalCoverageRecord] = []

    for tts_record in time_to_stockout_records:
        part_number = tts_record["part_number"]
        location = tts_record["location"]
        key = f"{part_number}|{location}"

        arrival_info = arrival_data.get(key)
        if not arrival_info:
            # No expected arrival
            records.append(
                ExpectedArrivalCoverageRecord(
                    part_number=part_number,
                    location=location,
                    will_cover_demand=False,
                    days_until_arrival=None,
                    arrival_quantity=0,
                    consumption_until_arrival=0.0,
                    coverage_ratio=0.0,
                )
            )
            continue

        days_until_arrival = arrival_info["days"]
        arrival_quantity = arrival_info["quantity"]

        # Calculate consumption until arrival
        daily_consumption = consumption_lookup.get(key, 0.0)
        if days_until_arrival > 0:
            consumption_until_arrival = daily_consumption * days_until_arrival
        else:
            consumption_until_arrival = 0.0

        # Coverage ratio
        if consumption_until_arrival > 0:
            coverage_ratio = arrival_quantity / consumption_until_arrival
        else:
            coverage_ratio = float("inf") if arrival_quantity > 0 else 0.0

        # Will cover if ratio >= 1.0
        will_cover_demand = coverage_ratio >= 1.0

        records.append(
            ExpectedArrivalCoverageRecord(
                part_number=part_number,
                location=location,
                will_cover_demand=will_cover_demand,
                days_until_arrival=days_until_arrival,
                arrival_quantity=arrival_quantity,
                consumption_until_arrival=consumption_until_arrival,
                coverage_ratio=coverage_ratio,
            )
        )

    LOGGER.info("Calculated expected arrival coverage for %d part-location combinations", len(records))
    return records

