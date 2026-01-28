"""Calculate reorder recommendation dimension.

Recommends reorder when PartLeadTime > time_to_stockout per part per location.
All calculations are location-specific.

Design Rationale:
- Simple but critical rule: reorder when lead time exceeds time to stockout. This ensures
  new inventory arrives before current stock runs out.
- Location-specific recommendations are essential because lead times and stockout times
  can vary significantly by location.
- Urgency score helps prioritize which reorders need immediate attention vs. those that
  can be planned.
"""

import logging

import polars as pl

from src.dimensions._location_enrichment import enrich_part_receipts_with_location

LOGGER = logging.getLogger(__name__)


def calculate_reorder_recommendation(
    time_to_stockout_df: pl.DataFrame, part_receipts_df: pl.DataFrame
) -> pl.DataFrame:
    """Calculate reorder recommendation per part per location.
    
    Recommends reorder when lead time exceeds time to stockout. This ensures new inventory
    arrives before current stock runs out, preventing stockouts.
    
    Design Rationale:
    - Core Rule: Reorder when `PartLeadTime > days_to_stockout`. This is the fundamental
      inventory management principle - if it takes longer to receive new stock than the
      time until stockout, you must reorder now to avoid stockout.
    - Excludes Already Out of Stock: Only recommends reorder for parts with positive
      days_to_stockout. Parts already out of stock need different actions (expedite,
      emergency orders, etc.).
    - Urgency Score: Calculates urgency (0-100) based on:
      * Excess lead time (how much longer lead time is vs stockout time): 0-60 points
      * Proximity to stockout (fewer days = more urgent): 0-40 points
      This helps prioritize which reorders need immediate attention vs. those that
      can be planned.
    - Location-Specific: Recommendations are per location because:
      * Lead times can vary by location (different suppliers, warehouses, logistics)
      * Stockout times vary by location (different consumption rates, inventory levels)
      * Restocking decisions are location-specific
    
    Args:
        time_to_stockout_df: Polars DataFrame from time_to_stockout dimension.
            Expected columns: part_number, location, total_availability, days_to_stockout, is_out_of_stock,
            days_to_stockout_lower_95ci, days_to_stockout_upper_95ci, avg_daily_consumption,
            consumption_last_date, consumption_data_quality_score, consumption_confidence_level,
            has_sufficient_consumption_data.
        part_receipts_df: Polars DataFrame from raw_part_receipts asset.
            Expected columns: PartNumber, Location, PartLeadTime.
            
    Returns:
        Polars DataFrame with columns:
            - part_number: Part number
            - location: Location code
            - total_availability: Latest total available quantity at location (from most recent qoh snapshot)
            - recommend_reorder: Boolean indicating if reorder is recommended
            - days_to_stockout: Days until stockout
            - days_to_stockout_lower_95ci: Lower bound of 95% prediction interval (worst case)
            - days_to_stockout_upper_95ci: Upper bound of 95% prediction interval (best case)
            - part_lead_time: Average lead time for this part-location
            - urgency_score: Urgency score (0-100, higher = more urgent)
            - consumption_units_per_day: Average daily consumption (units/day) for this part-location
            - last_available_consumption_date: Last date with consumption/sales data (YYYY-MM-DD)
            - consumption_data_quality_score: Data quality score (0-100) from consumption dimension
            - consumption_confidence_level: Confidence level ("high", "medium", "low", "insufficient")
            - has_sufficient_consumption_data: Boolean indicating if consumption has sufficient data (≥3 months)
    """
    if time_to_stockout_df.is_empty():
        LOGGER.warning("Empty time_to_stockout DataFrame provided")
        return pl.DataFrame(
            schema={
                "part_number": pl.Utf8,
                "location": pl.Utf8,
                "total_availability": pl.Int64,
                "recommend_reorder": pl.Boolean,
                "days_to_stockout": pl.Float64,
                "days_to_stockout_lower_95ci": pl.Float64,
                "days_to_stockout_upper_95ci": pl.Float64,
                "part_lead_time": pl.Float64,
                "urgency_score": pl.Float64,
                "consumption_units_per_day": pl.Float64,
                "last_available_consumption_date": pl.Utf8,
                "consumption_data_quality_score": pl.Float64,
                "consumption_confidence_level": pl.Utf8,
                "has_sufficient_consumption_data": pl.Boolean,
            }
        )
    
    # Get average lead time per part-location from part_receipts
    # Parse PartLeadTime (may be stored as string)
    def parse_lead_time(val: str | int | float | None) -> float | None:
        """Parse lead time from string or return numeric value."""
        if val is None:
            return None
        if isinstance(val, (int, float)):
            return float(val)
        if isinstance(val, str):
            cleaned = val.strip()
            if not cleaned:
                return None
            try:
                return float(cleaned)
            except (ValueError, TypeError):
                return None
        return None
    
    # Ensure Location column exists (enrich if needed)
    # Note: We don't have sales_backorders here, so we'll use UNKNOWN if missing
    # This is acceptable since we join with time_to_stockout which is location-specific
    if "Location" not in part_receipts_df.columns:
        LOGGER.warning(
            "Location column not found in part_receipts. "
            "Lead times will be calculated per part only, then joined with location-specific time_to_stockout."
        )
        # For reorder_recommendation, we can group by PartNumber only since we'll join with location-specific time_to_stockout
        # But to maintain location-specific calculations, we'll use a placeholder
        part_receipts_df = part_receipts_df.with_columns([pl.lit("ALL_LOCATIONS").alias("Location")])
    
    # Calculate lead times per part-location (or per part if location unavailable)
    # If Location is "ALL_LOCATIONS", group by PartNumber only
    lead_times = (
        part_receipts_df.filter(pl.col("PartLeadTime").is_not_null())
        .with_columns(
            [
                pl.col("PartLeadTime")
                .map_elements(parse_lead_time, return_dtype=pl.Float64)
                .alias("lead_time_parsed"),
            ]
        )
        .filter(pl.col("lead_time_parsed").is_not_null() & (pl.col("lead_time_parsed") > 0))
    )
    
    # Check if we have real locations or just "ALL_LOCATIONS"
    has_real_locations = (
        "Location" in lead_times.columns
        and lead_times.filter(pl.col("Location") != "ALL_LOCATIONS").height > 0
    )
    
    if has_real_locations:
        # Group by part and location
        lead_times = lead_times.group_by(["PartNumber", "Location"]).agg(
            pl.col("lead_time_parsed").mean().alias("part_lead_time")
        )
    else:
        # Group by part only (location not available)
        lead_times = lead_times.group_by(["PartNumber"]).agg(
            pl.col("lead_time_parsed").mean().alias("part_lead_time")
        )
    
    # Join time_to_stockout with lead times
    # If Location column exists in lead_times, join on both part_number and location
    # Otherwise, join on part_number only (location will come from time_to_stockout)
    if "Location" in lead_times.columns:
        result = time_to_stockout_df.join(
            lead_times.with_columns(
                [
                    pl.col("PartNumber").alias("part_number"),
                    pl.col("Location").alias("location"),
                ]
            ).select(["part_number", "location", "part_lead_time"]),
            on=["part_number", "location"],
            how="left",
        )
    else:
        # Lead times are per part only - join on part_number, location comes from time_to_stockout
        result = time_to_stockout_df.join(
            lead_times.with_columns([
                pl.col("PartNumber").alias("part_number"),
            ]).select(["part_number", "part_lead_time"]),
            on=["part_number"],
            how="left",
        )
    
    # Calculate reorder recommendation
    # Recommend reorder if:
    # 1. Not already out of stock (days_to_stockout is not None and > 0)
    # 2. Lead time > time_to_stockout (will run out before new order arrives)
    result = result.with_columns(
        [
            # Recommend reorder if lead time exceeds time to stockout
            (
                (pl.col("days_to_stockout").is_not_null())
                & (pl.col("days_to_stockout") > 0)
                & (pl.col("part_lead_time").is_not_null())
                & (pl.col("part_lead_time") > pl.col("days_to_stockout"))
            ).alias("recommend_reorder"),
        ]
    )
    
    # Calculate urgency score (0-100, higher = more urgent)
    # Based on:
    # - How much lead time exceeds stockout time (more excess = more urgent)
    # - How close to stockout (fewer days = more urgent)
    result = result.with_columns(
        [
            pl.when(
                (pl.col("recommend_reorder"))
                & (pl.col("days_to_stockout").is_not_null())
                & (pl.col("part_lead_time").is_not_null())
            )
            .then(
                # Urgency based on excess lead time and proximity to stockout
                (
                    # Excess lead time component (0-60 points)
                    (
                        (
                            (pl.col("part_lead_time") - pl.col("days_to_stockout"))
                            / pl.col("part_lead_time").clip(lower_bound=1.0)
                        )
                        * 60
                    ).clip(0, 60)
                    +
                    # Proximity to stockout component (0-40 points, fewer days = higher score)
                    (
                        (1.0 - (pl.col("days_to_stockout") / 90.0).clip(0, 1.0)) * 40
                    ).clip(0, 40)
                ).clip(0, 100)
            )
            .otherwise(0.0)
            .alias("urgency_score"),
        ]
    )
    
    # Fill nulls and select final columns
    # consumption_units_per_day and last_available_consumption_date come from time_to_stockout
    # (avg_daily_consumption and consumption_last_date)
    result = result.with_columns(
        [
            pl.col("recommend_reorder").fill_null(False),
            pl.col("part_lead_time").fill_null(0.0),
            pl.col("urgency_score").fill_null(0.0),
            pl.col("days_to_stockout_lower_95ci").fill_null(pl.col("days_to_stockout")),
            pl.col("days_to_stockout_upper_95ci").fill_null(pl.col("days_to_stockout")),
            pl.col("avg_daily_consumption").alias("consumption_units_per_day"),
            pl.col("consumption_last_date").alias("last_available_consumption_date"),
            pl.col("consumption_data_quality_score").fill_null(0.0),
            pl.col("consumption_confidence_level").fill_null("insufficient"),
            pl.col("has_sufficient_consumption_data").fill_null(False),
        ]
    )
    result = result.with_columns(
        [
            pl.col("total_availability").fill_null(0).cast(pl.Int64),
            pl.col("consumption_units_per_day").fill_null(0.0),
            pl.col("last_available_consumption_date").fill_null(""),
        ]
    ).select(
        [
            "part_number",
            "location",
            "total_availability",
            "recommend_reorder",
            "days_to_stockout",
            "days_to_stockout_lower_95ci",
            "days_to_stockout_upper_95ci",
            "part_lead_time",
            "urgency_score",
            "consumption_units_per_day",
            "last_available_consumption_date",
            "consumption_data_quality_score",
            "consumption_confidence_level",
            "has_sufficient_consumption_data",
        ]
    )
    
    LOGGER.info(
        "Calculated reorder recommendations for %d part-location combinations",
        len(result),
    )
    
    return result
