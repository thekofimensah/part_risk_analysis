"""Supplier reliability per location dimension: supplier performance metrics."""

import logging
from dataclasses import dataclass
from datetime import datetime
from typing import List

from src.config import LOGGER

LOGGER = logging.getLogger(__name__)


@dataclass
class SupplierReliabilityRecord:
    """Record of supplier reliability for a part at a location."""

    part_number: str
    location: str
    supplier: str
    reliability_score: float
    avg_lead_time: float
    lead_time_variance: float
    on_time_delivery_rate: float


def calculate_supplier_reliability(receipt_docs: List[dict]) -> List[SupplierReliabilityRecord]:
    """Calculate supplier reliability per part per location.

    Args:
        receipt_docs: List of receipt documents from part_receipts.

    Returns:
        List of SupplierReliabilityRecord objects with reliability metrics.
    """
    from collections import defaultdict
    import statistics

    # Group by part_number, location, and supplier
    supplier_data: dict[str, list[dict]] = defaultdict(list)

    for doc in receipt_docs:
        part_number = doc.get("PartNumber", "")
        location = doc.get("Location", "")
        supplier = doc.get("Supplier", "")
        lead_time = doc.get("PartLeadTime")
        date_released = doc.get("DateReleased", "")
        date_received = doc.get("DateReceived", "")

        if not part_number or not location or not supplier:
            continue

        key = f"{part_number}|{location}|{supplier}"

        # Calculate actual lead time if dates are available
        actual_lead_time = None
        if date_released and date_received:
            try:
                released = datetime.fromisoformat(date_released.replace("Z", "+00:00"))
                received = datetime.fromisoformat(date_received.replace("Z", "+00:00"))
                actual_lead_time = (received - released).days
            except (ValueError, AttributeError):
                pass

        supplier_data[key].append(
            {
                "part_number": part_number,
                "location": location,
                "supplier": supplier,
                "lead_time": lead_time if isinstance(lead_time, (int, float)) else None,
                "actual_lead_time": actual_lead_time,
            }
        )

    records: List[SupplierReliabilityRecord] = []

    for key, receipts in supplier_data.items():
        if len(receipts) < 2:
            # Need at least 2 receipts to calculate variance
            continue

        part_number = receipts[0]["part_number"]
        location = receipts[0]["location"]
        supplier = receipts[0]["supplier"]

        # Calculate lead time metrics
        lead_times = [
            r["lead_time"] for r in receipts if r["lead_time"] is not None
        ]
        actual_lead_times = [
            r["actual_lead_time"] for r in receipts if r["actual_lead_time"] is not None
        ]

        if not lead_times:
            continue

        avg_lead_time = sum(lead_times) / len(lead_times)
        lead_time_variance = (
            statistics.variance(lead_times) if len(lead_times) > 1 else 0.0
        )

        # On-time delivery rate (compare actual vs expected)
        on_time_count = 0
        if actual_lead_times and lead_times:
            for actual, expected in zip(actual_lead_times, lead_times):
                if expected and actual is not None:
                    # Consider on-time if within 20% of expected
                    if abs(actual - expected) <= expected * 0.2:
                        on_time_count += 1
            on_time_delivery_rate = on_time_count / len(actual_lead_times)
        else:
            on_time_delivery_rate = 0.5  # Default if no actual data

        # Reliability score: combination of variance and on-time rate
        # Lower variance = more reliable, higher on-time rate = more reliable
        variance_score = max(0.0, 1.0 - (lead_time_variance / (avg_lead_time + 1)))
        reliability_score = variance_score * 0.5 + on_time_delivery_rate * 0.5

        records.append(
            SupplierReliabilityRecord(
                part_number=part_number,
                location=location,
                supplier=supplier,
                reliability_score=reliability_score,
                avg_lead_time=avg_lead_time,
                lead_time_variance=lead_time_variance,
                on_time_delivery_rate=on_time_delivery_rate,
            )
        )

    LOGGER.info("Calculated supplier reliability for %d part-location-supplier combinations", len(records))
    return records

