"""Consumption velocity dimension: monthly consumption rate and trend per location."""

import logging
from dataclasses import dataclass
from typing import List

from src.config import LOGGER

LOGGER = logging.getLogger(__name__)


@dataclass
class ConsumptionVelocityRecord:
    """Record of consumption velocity for a part at a location."""

    part_number: str
    location: str
    monthly_consumption: float
    consumption_trend: str  # "increasing", "decreasing", "stable"
    avg_monthly_consumption: float


def calculate_consumption_velocity(sales_history_docs: List[dict]) -> List[ConsumptionVelocityRecord]:
    """Calculate consumption velocity per part per location.

    Args:
        sales_history_docs: List of sales history documents from sales_history index.

    Returns:
        List of ConsumptionVelocityRecord objects with consumption rates and trends.
    """
    from collections import defaultdict

    # Group by part_number and location
    consumption_by_part_location: dict[str, list[dict]] = defaultdict(list)

    for doc in sales_history_docs:
        part_number = doc.get("PartNumber", "")
        location = doc.get("Location", "")
        quantity = doc.get("Quantity", 0)
        date = doc.get("Date", "")

        if part_number and location:
            key = f"{part_number}|{location}"
            consumption_by_part_location[key].append(
                {"quantity": quantity, "date": date, "part_number": part_number, "location": location}
            )

    records: List[ConsumptionVelocityRecord] = []

    for key, history in consumption_by_part_location.items():
        if len(history) < 2:
            # Need at least 2 data points to determine trend
            continue

        # Sort by date
        history.sort(key=lambda x: x["date"])

        quantities = [h["quantity"] for h in history]
        avg_consumption = sum(quantities) / len(quantities) if quantities else 0.0

        # Simple trend: compare last 3 months to previous 3 months
        if len(quantities) >= 6:
            recent_avg = sum(quantities[-3:]) / 3
            previous_avg = sum(quantities[-6:-3]) / 3
            if recent_avg > previous_avg * 1.1:
                trend = "increasing"
            elif recent_avg < previous_avg * 0.9:
                trend = "decreasing"
            else:
                trend = "stable"
        elif len(quantities) >= 2:
            # Simple comparison: last vs first
            if quantities[-1] > quantities[0] * 1.1:
                trend = "increasing"
            elif quantities[-1] < quantities[0] * 0.9:
                trend = "decreasing"
            else:
                trend = "stable"
        else:
            trend = "stable"

        part_number = history[0]["part_number"]
        location = history[0]["location"]
        latest_consumption = quantities[-1] if quantities else 0.0

        records.append(
            ConsumptionVelocityRecord(
                part_number=part_number,
                location=location,
                monthly_consumption=latest_consumption,
                consumption_trend=trend,
                avg_monthly_consumption=avg_consumption,
            )
        )

    LOGGER.info("Calculated consumption velocity for %d part-location combinations", len(records))
    return records

