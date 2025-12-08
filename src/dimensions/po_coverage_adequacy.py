"""PO coverage adequacy dimension: checks if existing PO covers demand gap until arrival."""

import logging
from dataclasses import dataclass
from datetime import datetime
from typing import List

from src.config import LOGGER

LOGGER = logging.getLogger(__name__)


@dataclass
class POCoverageAdequacyRecord:
    """Record of PO coverage adequacy for a part at a location."""

    part_number: str
    location: str
    coverage_adequate: bool
    outstanding_po_quantity: int
    days_until_arrival: float | None
    consumption_until_arrival: float
    coverage_ratio: float  # po_quantity / consumption_until_arrival


def calculate_po_coverage_adequacy(
    time_to_stockout_records: List[dict],
    receipt_docs: List[dict],
    backorder_docs: List[dict],
    consumption_velocity_records: List[dict],
) -> List[POCoverageAdequacyRecord]:
    """Calculate PO coverage adequacy per part per location.

    Args:
        time_to_stockout_records: List of time to stockout records.
        receipt_docs: List of receipt documents from part_receipts (for outstanding POs).
        backorder_docs: List of backorder documents (for expected arrival dates).
        consumption_velocity_records: List of consumption velocity records.

    Returns:
        List of POCoverageAdequacyRecord objects with coverage analysis.
    """
    from collections import defaultdict

    # Create consumption lookup
    consumption_lookup: dict[str, float] = {}
    for cv_record in consumption_velocity_records:
        key = f"{cv_record['part_number']}|{cv_record['location']}"
        daily = cv_record["avg_monthly_consumption"] / 30.0
        consumption_lookup[key] = daily

    # Aggregate outstanding PO quantities by part and location
    po_quantities: dict[str, int] = defaultdict(int)
    for doc in receipt_docs:
        part_number = doc.get("PartNumber", "")
        location = doc.get("Location", "")
        quantity_remaining = doc.get("QuantityRemaining", 0)
        if part_number and location and quantity_remaining:
            key = f"{part_number}|{location}"
            po_quantities[key] += quantity_remaining

    # Get expected arrival dates from backorders
    arrival_dates: dict[str, list[dict]] = defaultdict(list)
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

                        arrival_dates[key].append({"days": days_until, "quantity": arrival_qty})
                    except (ValueError, AttributeError):
                        pass

    records: List[POCoverageAdequacyRecord] = []

    for tts_record in time_to_stockout_records:
        part_number = tts_record["part_number"]
        location = tts_record["location"]
        key = f"{part_number}|{location}"

        outstanding_po_qty = po_quantities.get(key, 0)

        # Get earliest arrival date
        arrivals = arrival_dates.get(key, [])
        if arrivals:
            earliest_arrival = min(arrivals, key=lambda x: x["days"])
            days_until_arrival = earliest_arrival["days"]
            arrival_qty = earliest_arrival["quantity"]
        else:
            days_until_arrival = None
            arrival_qty = 0

        # Calculate consumption until arrival
        daily_consumption = consumption_lookup.get(key, 0.0)
        if days_until_arrival and days_until_arrival > 0:
            consumption_until_arrival = daily_consumption * days_until_arrival
        else:
            consumption_until_arrival = 0.0

        # Total PO coverage (outstanding + arriving)
        total_po_qty = outstanding_po_qty + arrival_qty

        # Coverage ratio
        if consumption_until_arrival > 0:
            coverage_ratio = total_po_qty / consumption_until_arrival
        else:
            coverage_ratio = float("inf") if total_po_qty > 0 else 0.0

        # Coverage is adequate if ratio >= 1.0
        coverage_adequate = coverage_ratio >= 1.0

        records.append(
            POCoverageAdequacyRecord(
                part_number=part_number,
                location=location,
                coverage_adequate=coverage_adequate,
                outstanding_po_quantity=outstanding_po_qty,
                days_until_arrival=days_until_arrival,
                consumption_until_arrival=consumption_until_arrival,
                coverage_ratio=coverage_ratio,
            )
        )

    LOGGER.info("Calculated PO coverage adequacy for %d part-location combinations", len(records))
    return records

