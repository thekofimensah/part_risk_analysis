"""Reorder recommendation dimension: recommends reorder when PartLeadTime > time_to_stockout."""

import logging
from dataclasses import dataclass
from typing import List

from src.config import LOGGER

LOGGER = logging.getLogger(__name__)


@dataclass
class ReorderRecommendationRecord:
    """Record of reorder recommendation for a part at a location."""

    part_number: str
    location: str
    recommend_reorder: bool
    time_to_stockout: float | None
    part_lead_time: float
    urgency_score: float  # 0-1, higher = more urgent


def calculate_reorder_recommendation(
    time_to_stockout_records: List[dict],
    receipt_docs: List[dict],
    reorder_required_records: List[dict] | None = None,
) -> List[ReorderRecommendationRecord]:
    """Calculate reorder recommendations per part per location.

    Args:
        time_to_stockout_records: List of time to stockout records.
        receipt_docs: List of receipt documents from part_receipts (for lead times).
        reorder_required_records: Optional list of reorder required records (for urgency).

    Returns:
        List of ReorderRecommendationRecord objects with recommendations.
    """
    # Create lookup for lead times by part and location
    lead_time_lookup: dict[str, float] = {}
    for doc in receipt_docs:
        part_number = doc.get("PartNumber", "")
        location = doc.get("Location", "")
        lead_time = doc.get("PartLeadTime")
        if part_number and location and lead_time:
            key = f"{part_number}|{location}"
            # Use average if multiple entries
            if key not in lead_time_lookup:
                lead_time_lookup[key] = []
            if isinstance(lead_time, (int, float)):
                lead_time_lookup[key].append(float(lead_time))

    # Average lead times
    for key in lead_time_lookup:
        lead_time_lookup[key] = sum(lead_time_lookup[key]) / len(lead_time_lookup[key])

    # Create urgency lookup from reorder_required if available
    urgency_lookup: dict[str, bool] = {}
    if reorder_required_records:
        for record in reorder_required_records:
            key = f"{record['part_number']}|{record['location']}"
            urgency_lookup[key] = True

    records: List[ReorderRecommendationRecord] = []

    for tts_record in time_to_stockout_records:
        part_number = tts_record["part_number"]
        location = tts_record["location"]
        days_to_stockout = tts_record.get("days_to_stockout")

        key = f"{part_number}|{location}"
        part_lead_time = lead_time_lookup.get(key, 0.0)

        # Recommend reorder if lead time exceeds time to stockout
        if days_to_stockout is not None and part_lead_time > 0:
            recommend_reorder = part_lead_time > days_to_stockout
        else:
            # If no stockout time or no lead time, don't recommend
            recommend_reorder = False

        # Urgency score: based on how close we are to stockout vs lead time
        if days_to_stockout is not None and part_lead_time > 0:
            if days_to_stockout <= 0:
                urgency_score = 1.0  # Already out of stock
            elif days_to_stockout < part_lead_time:
                # Stockout before lead time - very urgent
                urgency_score = 1.0 - (days_to_stockout / part_lead_time)
            else:
                # Some buffer, but still urgent if close
                buffer_days = days_to_stockout - part_lead_time
                urgency_score = max(0.0, 1.0 - (buffer_days / (part_lead_time * 2)))
        else:
            urgency_score = 0.0

        # Boost urgency if reorder is required
        if key in urgency_lookup:
            urgency_score = min(1.0, urgency_score + 0.2)

        records.append(
            ReorderRecommendationRecord(
                part_number=part_number,
                location=location,
                recommend_reorder=recommend_reorder,
                time_to_stockout=days_to_stockout,
                part_lead_time=part_lead_time,
                urgency_score=urgency_score,
            )
        )

    LOGGER.info("Calculated reorder recommendations for %d part-location combinations", len(records))
    return records

