"""Backorder impact severity dimension: severity of backorders based on dollar value, customer type, and fill rate."""

import logging
from dataclasses import dataclass
from typing import List

from src.config import LOGGER

LOGGER = logging.getLogger(__name__)


@dataclass
class BackorderImpactSeverityRecord:
    """Record of backorder impact severity for a part at a location."""

    part_number: str
    location: str
    severity_score: float
    backorder_dollar_value: float
    customer_type: str
    fill_rate: float
    quantity_backordered: int


def calculate_backorder_impact_severity(backorder_docs: List[dict]) -> List[BackorderImpactSeverityRecord]:
    """Calculate backorder impact severity per part per location.

    Args:
        backorder_docs: List of backorder documents from sales_backorders.

    Returns:
        List of BackorderImpactSeverityRecord objects with severity scores.
    """
    # Customer type severity weights
    CUSTOMER_SEVERITY = {
        "Export": 1.0,
        "Domestic": 0.8,
        "Canada": 0.7,
        "Mexico": 0.7,
    }

    records: List[BackorderImpactSeverityRecord] = []

    for doc in backorder_docs:
        part_number = doc.get("PartNumber", "")
        location = doc.get("Location", "")
        backorder_amount_str = doc.get("BackOrderDollarAmount", "0")
        customer_type = doc.get("CustomerType", "")
        fill_rate = doc.get("OrderFillRate", 1.0)
        quantity = doc.get("QuantityBackOrdered", 0)

        if not part_number or not location:
            continue

        # Parse dollar amount (may be stored as text)
        try:
            backorder_amount = float(backorder_amount_str.replace(",", "").replace("$", ""))
        except (ValueError, AttributeError):
            backorder_amount = 0.0

        # Customer type severity
        customer_severity = CUSTOMER_SEVERITY.get(customer_type, 0.5)

        # Fill rate impact (lower fill rate = higher severity)
        fill_rate_impact = 1.0 - fill_rate

        # Severity score: weighted combination
        # Normalize dollar value (assume max $100k for normalization)
        dollar_normalized = min(backorder_amount / 100000.0, 1.0)

        severity_score = (
            dollar_normalized * 0.5
            + customer_severity * 0.3
            + fill_rate_impact * 0.2
        )

        records.append(
            BackorderImpactSeverityRecord(
                part_number=part_number,
                location=location,
                severity_score=severity_score,
                backorder_dollar_value=backorder_amount,
                customer_type=customer_type,
                fill_rate=fill_rate,
                quantity_backordered=quantity,
            )
        )

    LOGGER.info("Calculated backorder impact severity for %d records", len(records))
    return records

