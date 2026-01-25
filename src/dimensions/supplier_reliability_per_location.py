"""Calculate supplier reliability per location dimension.

Calculates supplier performance metrics (lead time variance, on-time delivery rate) per location.

Design Rationale:
- Supplier reliability is critical for inventory planning - unreliable suppliers require
  higher safety stock and earlier reorder points.
- Combines multiple metrics (variance, on-time rate, average lead time) into a single
  reliability score for easy comparison and decision-making.
- Location-specific calculation accounts for supplier performance variations by location
  (e.g., different warehouses, regional logistics).
- Uses coefficient of variation for lead time variance to normalize across different
  average lead times (a 5-day variance is more significant for a 10-day average than
  a 30-day average).
"""

import logging
from datetime import datetime

import polars as pl

LOGGER = logging.getLogger(__name__)


def calculate_supplier_reliability_per_location(part_receipts_df: pl.DataFrame) -> pl.DataFrame:
    """Calculate supplier reliability per part per location.
    
    Calculates supplier performance metrics and combines them into a reliability score.
    This dimension helps identify reliable suppliers for inventory planning decisions.
    
    Design Rationale:
    - Multi-Metric Approach: Combines lead time variance, on-time delivery rate, and
      average lead time into a single score (0-100) for easy comparison. This avoids
      the complexity of managing multiple separate metrics.
    - Coefficient of Variation: Uses coefficient of variation (std/mean) for lead time
      variance to normalize across different average lead times. A 5-day variance is
      more significant for a 10-day average (50% variation) than for a 30-day average
      (17% variation).
    - On-Time Tolerance: Uses 10% tolerance (actual <= expected * 1.1) for on-time
      delivery to account for reasonable delays while still penalizing significant
      lateness.
    - Score Components:
      * On-time delivery rate: 0-50 points (most important - reliability is about
        predictability)
      * Low lead time variance: 0-30 points (consistency matters)
      * Reasonable average lead time: 0-20 points (shorter is better, but not too low
        to avoid unrealistic expectations)
    - Location-Specific: Calculates per location because supplier performance can vary
      by location (different warehouses, regional logistics, local supplier relationships).
    
    Args:
        part_receipts_df: Polars DataFrame from raw_part_receipts asset.
            Expected columns: PartNumber, Location, Supplier, PartLeadTime, DateReleased,
            DateReceived, QuantityReceived.
            
    Returns:
        Polars DataFrame with columns:
            - part_number: Part number
            - location: Location code
            - supplier: Supplier code
            - reliability_score: Reliability score (0-100, higher = more reliable)
            - avg_lead_time: Average lead time in days
            - lead_time_variance: Variance in lead times (coefficient of variation, lower = more reliable)
            - on_time_delivery_rate: Percentage of deliveries on time (0.0-1.0, within 10% tolerance)
            - total_receipts: Number of receipts analyzed
    """
    if part_receipts_df.is_empty():
        LOGGER.warning("Empty part_receipts DataFrame provided")
        return pl.DataFrame(
            schema={
                "part_number": pl.Utf8,
                "location": pl.Utf8,
                "supplier": pl.Utf8,
                "reliability_score": pl.Float64,
                "avg_lead_time": pl.Float64,
                "lead_time_variance": pl.Float64,
                "on_time_delivery_rate": pl.Float64,
                "total_receipts": pl.Int64,
            }
        )
    
    # Check if Location column exists
    # Note: part_receipts may not have Location column in downloaded data
    # If missing, we'll calculate per part-supplier only (not per location)
    # This is a limitation when Location is not available
    if "Location" not in part_receipts_df.columns:
        LOGGER.warning(
            "Location column not found in part_receipts. "
            "Calculating supplier reliability per part-supplier only (not per location)."
        )
        # Use "ALL_LOCATIONS" as placeholder to indicate location-agnostic calculation
        part_receipts_df = part_receipts_df.with_columns([pl.lit("ALL_LOCATIONS").alias("Location")])
    
    # Filter for records with both DateReleased and DateReceived
    receipts = part_receipts_df.filter(
        pl.col("DateReleased").is_not_null() & pl.col("DateReceived").is_not_null()
    )
    
    if receipts.is_empty():
        LOGGER.warning("No receipts with both DateReleased and DateReceived")
        return pl.DataFrame(
            schema={
                "part_number": pl.Utf8,
                "location": pl.Utf8,
                "supplier": pl.Utf8,
                "reliability_score": pl.Float64,
                "avg_lead_time": pl.Float64,
                "lead_time_variance": pl.Float64,
                "on_time_delivery_rate": pl.Float64,
                "total_receipts": pl.Int64,
            }
        )
    
    # Calculate actual lead time from dates
    def calculate_lead_time_days(released: str, received: str) -> int | None:
        """Calculate lead time in days from date strings."""
        try:
            if not released or not received:
                return None
            released_date = datetime.strptime(released, "%Y-%m-%d").date()
            received_date = datetime.strptime(received, "%Y-%m-%d").date()
            return (received_date - released_date).days
        except (ValueError, TypeError):
            return None
    
    receipts = receipts.with_columns(
        [
            pl.struct(["DateReleased", "DateReceived"])
            .map_elements(
                lambda x: calculate_lead_time_days(x["DateReleased"], x["DateReceived"]),
                return_dtype=pl.Int64,
            )
            .alias("actual_lead_time"),
        ]
    )
    
    # Filter for valid lead times
    receipts = receipts.filter(pl.col("actual_lead_time").is_not_null() & (pl.col("actual_lead_time") >= 0))
    
    if receipts.is_empty():
        LOGGER.warning("No receipts with valid lead times")
        return pl.DataFrame(
            schema={
                "part_number": pl.Utf8,
                "location": pl.Utf8,
                "supplier": pl.Utf8,
                "reliability_score": pl.Float64,
                "avg_lead_time": pl.Float64,
                "lead_time_variance": pl.Float64,
                "on_time_delivery_rate": pl.Float64,
                "total_receipts": pl.Int64,
            }
        )
    
    # Aggregate by part-location-supplier
    supplier_stats = (
        receipts.group_by(["PartNumber", "Location", "Supplier"])
        .agg(
            [
                pl.col("actual_lead_time").mean().alias("avg_lead_time"),
                pl.col("actual_lead_time").std().alias("lead_time_std"),
                pl.col("actual_lead_time").count().alias("total_receipts"),
                # Use PartLeadTime as expected lead time if available
                pl.col("PartLeadTime")
                .cast(pl.Utf8, strict=False)
                .map_elements(
                    lambda x: float(x) if x and str(x).strip() else None,
                    return_dtype=pl.Float64,
                )
                .mean()
                .alias("expected_lead_time"),
            ]
        )
    )
    
    # Calculate on-time delivery rate
    # A delivery is "on time" if actual_lead_time <= expected_lead_time * 1.1 (10% tolerance)
    def calculate_on_time_rate(group_df: pl.DataFrame, expected_lead_time: float | None) -> float:
        """Calculate on-time delivery rate for a supplier group."""
        if len(group_df) == 0:
            return 0.0
        
        if expected_lead_time is None or expected_lead_time <= 0:
            # If no expected lead time, use average as baseline
            expected = group_df["actual_lead_time"].mean()
        else:
            expected = expected_lead_time
        
        if expected is None or expected <= 0:
            return 0.0
        
        # On time if within 10% of expected
        tolerance = expected * 1.1
        on_time_count = len(
            group_df.filter(pl.col("actual_lead_time") <= tolerance)
        )
        return on_time_count / len(group_df) if len(group_df) > 0 else 0.0
    
    # Calculate on-time rate per supplier group
    on_time_rates = []
    for part_loc_supplier in supplier_stats.iter_rows(named=True):
        part_number = part_loc_supplier["PartNumber"]
        location = part_loc_supplier["Location"]
        supplier = part_loc_supplier["Supplier"]
        expected_lead_time = part_loc_supplier.get("expected_lead_time")
        
        group_data = receipts.filter(
            (pl.col("PartNumber") == part_number)
            & (pl.col("Location") == location)
            & (pl.col("Supplier") == supplier)
        )
        
        on_time_rate = calculate_on_time_rate(group_data, expected_lead_time)
        on_time_rates.append({
            "PartNumber": part_number,
            "Location": location,
            "Supplier": supplier,
            "on_time_delivery_rate": on_time_rate,
        })
    
    on_time_df = pl.DataFrame(on_time_rates)
    
    # Join on-time rates with supplier stats
    result = supplier_stats.join(
        on_time_df,
        on=["PartNumber", "Location", "Supplier"],
        how="left",
    ).with_columns([pl.col("on_time_delivery_rate").fill_null(0.0)])
    
    # Calculate lead time variance (coefficient of variation)
    result = result.with_columns(
        [
            # Variance as coefficient of variation
            # If std is null (only one receipt), variance is 0 (perfect consistency)
            pl.when(pl.col("lead_time_std").is_not_null())
            .then(pl.col("lead_time_std") / pl.col("avg_lead_time").clip(lower_bound=1.0))
            .otherwise(0.0)
            .alias("lead_time_variance"),
        ]
    )
    
    # Calculate reliability score (0-100, higher = more reliable)
    # Components:
    # - On-time delivery rate (0-50 points)
    # - Low lead time variance (0-30 points, inverse)
    # - Reasonable average lead time (0-20 points, lower is better but not too low)
    
    # Normalize variance (lower is better, max variance gets 0 points)
    max_variance = result["lead_time_variance"].max()
    if max_variance is None:
        max_variance = 1.0
    else:
        max_variance = max(max_variance, 1.0)  # Ensure at least 1.0
    variance_score = (
        (1.0 - (pl.col("lead_time_variance") / max_variance)) * 30
    ).clip(0, 30)
    
    # On-time delivery score
    on_time_score = pl.col("on_time_delivery_rate") * 50
    
    # Average lead time score (normalized, lower is better but not too low)
    # Assume reasonable range is 0-90 days
    avg_lead_score = (
        (1.0 - (pl.col("avg_lead_time") / 90.0).clip(0, 1.0)) * 20
    ).clip(0, 20)
    
    result = result.with_columns(
        [
            (on_time_score + variance_score + avg_lead_score)
            .clip(0, 100)
            .alias("reliability_score"),
        ]
    )
    
    # Rename and select final columns
    result = result.with_columns(
        [
            pl.col("PartNumber").alias("part_number"),
            pl.col("Location").alias("location"),
            pl.col("Supplier").alias("supplier"),
        ]
    ).select(
        [
            "part_number",
            "location",
            "supplier",
            "reliability_score",
            "avg_lead_time",
            "lead_time_variance",
            "on_time_delivery_rate",
            "total_receipts",
        ]
    )
    
    LOGGER.info(
        "Calculated supplier reliability for %d part-location-supplier combinations",
        len(result),
    )
    
    return result
