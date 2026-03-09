"""Calculate reorder recommendation dimension.

Recommends reorder when PartLeadTime > time_to_stockout per part per location, unless
coverage (from PO coverage or expected arrival) already covers demand. All calculations
are location-specific.

Design Rationale:
- Core rule: reorder when lead time exceeds time to stockout, unless already covered.
- When po_coverage_adequacy is provided: "covered" POs do not need reorder; "covered but
  marginal" or "covered but late" are marked for attention, not reordered.
- Location-specific recommendations are essential because lead times and stockout times
  can vary significantly by location.
- Urgency score helps prioritize which reorders need immediate attention.
"""

import logging

import polars as pl

from src.dimensions._location_enrichment import enrich_part_receipts_with_location

LOGGER = logging.getLogger(__name__)


def calculate_reorder_recommendation(
    time_to_stockout_df: pl.DataFrame,
    part_receipts_df: pl.DataFrame,
    po_coverage_adequacy_df: pl.DataFrame | None = None,
    expected_arrival_coverage_df: pl.DataFrame | None = None,
    backorder_severity_df: pl.DataFrame | None = None,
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
        po_coverage_adequacy_df: Optional DataFrame from po_coverage_adequacy dimension.
            When provided, must have columns part_number, location, coverage_adequate,
            coverage_marginal. Rows with coverage_adequate=True do not get recommend_reorder.
        expected_arrival_coverage_df: Optional DataFrame from expected_arrival_coverage dimension.
            When provided, must have columns part_number, location, will_cover_demand,
            coverage_marginal. Rows with will_cover_demand=True do not get recommend_reorder.
        backorder_severity_df: Optional DataFrame from backorder_impact_severity dimension.
            When provided, must have columns part_number, location, severity_score (0-100);
            optionally backorder_dollar_value (propagated to output).
            Used for prioritization: reorder_priority combines urgency_score and severity_score
            so high-severity reorders rank higher (e.g. sort by reorder_priority when recommend_reorder).
            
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
            - urgency_score: Urgency score (0-100, higher = more urgent, time-based)
            - severity_score: Backorder impact severity (0-100) when backorder_severity provided
            - reorder_priority: Combined priority (0-100) for recommend_reorder rows: 0.6*urgency + 0.4*severity; for sorting/prioritization
            - backorder_dollar_value: Total backorder dollar amount at part-location (from backorder_severity when provided, else 0.0)
            - consumption_units_per_day: Average daily consumption (units/day) for this part-location
            - last_available_consumption_date: Last date with consumption/sales data (YYYY-MM-DD)
            - consumption_data_quality_score: Data quality score (0-100) from consumption dimension
            - consumption_confidence_level: Confidence level ("high", "medium", "low", "insufficient")
            - has_sufficient_consumption_data: Boolean indicating if consumption has sufficient data (≥3 months)
            - needs_attention: True when covered AND marginal (coverage ratio in [0.95, 1.05] from
              po_coverage_adequacy or expected_arrival_coverage). Zero rows is normal if no
              part-locations fall in that band.
    """
    if time_to_stockout_df.is_empty():
        LOGGER.warning("Empty time_to_stockout DataFrame provided")
        return pl.DataFrame(
            schema={
                "part_number": pl.Utf8,
                "location": pl.Utf8,
                "recommend_reorder": pl.Boolean,
                "why_reorder": pl.Utf8,
                "urgency_band": pl.Utf8,
                "urgency_score": pl.Float64,
                "severity_score": pl.Float64,
                "reorder_priority": pl.Float64,
                "needs_attention": pl.Boolean,
                "quantity_available": pl.Int64,
                "total_availability": pl.Int64,
                "days_until_stockout": pl.Float64,
                "days_to_stockout_lower_95ci": pl.Float64,
                "days_to_stockout_upper_95ci": pl.Float64,
                "part_lead_time": pl.Float64,
                "gap_days_lead_minus_stockout": pl.Float64,
                "consumption_units_per_day": pl.Float64,
                "last_available_consumption_date": pl.Utf8,
                "consumption_data_quality_score": pl.Float64,
            "consumption_confidence_level": pl.Utf8,
            "has_sufficient_consumption_data": pl.Boolean,
            "backorder_dollar_value": pl.Float64,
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
    
    # Optional: join PO coverage; when coverage_adequate, do not recommend reorder
    if po_coverage_adequacy_df is not None and not po_coverage_adequacy_df.is_empty():
        needed = ["part_number", "location", "coverage_adequate", "coverage_marginal"]
        if all(c in po_coverage_adequacy_df.columns for c in needed):
            result = result.join(
                po_coverage_adequacy_df.select(needed),
                on=["part_number", "location"],
                how="left",
            )
            result = result.with_columns(
                [
                    pl.col("coverage_adequate").fill_null(False),
                    pl.col("coverage_marginal").fill_null(False),
                ]
            )
        else:
            result = result.with_columns(
                [pl.lit(False).alias("coverage_adequate"), pl.lit(False).alias("coverage_marginal")]
            )
    else:
        result = result.with_columns(
            [pl.lit(False).alias("coverage_adequate"), pl.lit(False).alias("coverage_marginal")]
        )

    # Optional: join expected arrival coverage; when will_cover_demand, do not recommend reorder
    if expected_arrival_coverage_df is not None and not expected_arrival_coverage_df.is_empty():
        ea_needed = ["part_number", "location", "will_cover_demand", "coverage_marginal"]
        if all(c in expected_arrival_coverage_df.columns for c in ea_needed):
            ea = expected_arrival_coverage_df.select(
                pl.col("part_number"),
                pl.col("location"),
                pl.col("will_cover_demand").alias("ea_will_cover"),
                pl.col("coverage_marginal").alias("ea_marginal"),
            )
            result = result.join(ea, on=["part_number", "location"], how="left")
            result = result.with_columns(
                [
                    pl.col("ea_will_cover").fill_null(False),
                    pl.col("ea_marginal").fill_null(False),
                ]
            )
        else:
            result = result.with_columns(
                [pl.lit(False).alias("ea_will_cover"), pl.lit(False).alias("ea_marginal")]
            )
    else:
        result = result.with_columns(
            [pl.lit(False).alias("ea_will_cover"), pl.lit(False).alias("ea_marginal")]
        )

    # Covered = PO adequate OR expected arrival will cover; marginal = either is marginal
    result = result.with_columns(
        [
            (pl.col("coverage_adequate") | pl.col("ea_will_cover")).alias("covered"),
            (pl.col("coverage_marginal") | pl.col("ea_marginal")).alias("any_marginal"),
        ]
    )

    # Calculate reorder recommendation
    # Recommend reorder if:
    # 1. Not already out of stock (days_to_stockout is not None and > 0)
    # 2. Lead time > time_to_stockout (will run out before new order arrives)
    # 3. Not covered (neither PO coverage_adequate nor expected arrival will_cover_demand)
    base_reorder = (
        (pl.col("days_to_stockout").is_not_null())
        & (pl.col("days_to_stockout") > 0)
        & (pl.col("part_lead_time").is_not_null())
        & (pl.col("part_lead_time") > pl.col("days_to_stockout"))
    )
    result = result.with_columns(
        [
            (base_reorder & ~pl.col("covered")).alias("recommend_reorder"),
            (pl.col("covered") & pl.col("any_marginal")).alias("needs_attention"),
        ]
    )

    # Optional: join backorder severity for prioritization (urgency + impact); propagate backorder_dollar_value
    if backorder_severity_df is not None and not backorder_severity_df.is_empty() and "severity_score" in backorder_severity_df.columns:
        severity_cols = ["part_number", "location", "severity_score"]
        if "backorder_dollar_value" in backorder_severity_df.columns:
            severity_cols.append("backorder_dollar_value")
        result = result.join(
            backorder_severity_df.select(severity_cols),
            on=["part_number", "location"],
            how="left",
        )
        result = result.with_columns(pl.col("severity_score").fill_null(0.0))
        if "backorder_dollar_value" in result.columns:
            result = result.with_columns(pl.col("backorder_dollar_value").fill_null(0.0))
    else:
        result = result.with_columns(pl.lit(0.0).alias("severity_score"))
    if "backorder_dollar_value" not in result.columns:
        result = result.with_columns(pl.lit(0.0).alias("backorder_dollar_value"))
    
    # urgency_band (critical <7 days, elevated <30, normal)
    result = result.with_columns(
        pl.when(pl.col("recommend_reorder") & (pl.col("days_to_stockout").is_not_null()))
        .then(
            pl.when(pl.col("days_to_stockout") < 7)
            .then(pl.lit("critical"))
            .when(pl.col("days_to_stockout") < 30)
            .then(pl.lit("elevated"))
            .otherwise(pl.lit("normal"))
        )
        .otherwise(pl.lit(""))
        .alias("urgency_band")
    )

    # Urgency score (0-100): piecewise boost for critical/elevated
    proximity_expr = (
        pl.when(pl.col("days_to_stockout") < 7)
        .then(40.0)
        .when(pl.col("days_to_stockout") < 30)
        .then(40.0 * (1.0 - (pl.col("days_to_stockout") - 7) / 23.0))
        .otherwise((1.0 - (pl.col("days_to_stockout") / 90.0).clip(0, 1.0)) * 40.0)
        .clip(0, 40)
    )
    result = result.with_columns(
        [
            pl.when(
                (pl.col("recommend_reorder"))
                & (pl.col("days_to_stockout").is_not_null())
                & (pl.col("part_lead_time").is_not_null())
            )
            .then(
                (
                    (
                        (
                            (pl.col("part_lead_time") - pl.col("days_to_stockout"))
                            / pl.col("part_lead_time").clip(lower_bound=1.0)
                        )
                        * 60
                    ).clip(0, 60)
                    + proximity_expr
                ).clip(0, 100)
            )
            .otherwise(0.0)
            .alias("urgency_score"),
        ]
    )

    # reorder_priority: combined 0-100 for prioritization (time urgency + backorder impact). Use for sorting when recommend_reorder.
    result = result.with_columns(
        (
            pl.col("urgency_score") * 0.6 + pl.col("severity_score") * 0.4
        ).clip(0, 100).alias("reorder_priority")
    )

    # Human-interpretable columns: so a reader can see why reorder is recommended
    result = result.with_columns(
        [
            pl.col("days_to_stockout").alias("days_until_stockout"),
            pl.when(pl.col("recommend_reorder") & pl.col("part_lead_time").is_not_null() & pl.col("days_to_stockout").is_not_null())
            .then((pl.col("part_lead_time") - pl.col("days_to_stockout")).clip(lower_bound=0))
            .otherwise(None)
            .alias("gap_days_lead_minus_stockout"),
        ]
    )
    # quantity_available: from time_to_stockout (ensure present)
    if "quantity_available" not in result.columns:
        result = result.with_columns(pl.col("total_availability").alias("quantity_available"))

    # Consumption aliases needed for why_reorder (before building the string)
    result = result.with_columns(
        [
            pl.col("avg_daily_consumption").alias("consumption_units_per_day"),
            pl.col("consumption_last_date").alias("last_available_consumption_date"),
        ]
    )

    # why_reorder: single sentence explaining why reorder is needed (human-interpretable)
    # Cast to Float64 before round so columns that are all-null (e.g. no consumption) are numeric
    lead_days_str = pl.col("part_lead_time").cast(pl.Float64).fill_null(0).round(0).cast(pl.Utf8)
    stockout_days_str = pl.col("days_until_stockout").cast(pl.Float64).fill_null(0).round(0).cast(pl.Utf8)
    result = result.with_columns(
        pl.when(pl.col("recommend_reorder"))
        .then(
            pl.concat_str(
                [
                    pl.lit("Lead time ("),
                    lead_days_str,
                    pl.lit(" days) exceeds time to stockout ("),
                    stockout_days_str,
                    pl.lit(" days) by "),
                    pl.col("gap_days_lead_minus_stockout").fill_null(0).round(0).cast(pl.Utf8),
                    pl.lit(" days; current stock "),
                    pl.col("quantity_available").cast(pl.Utf8),
                    pl.lit(" units at "),
                    pl.col("avg_daily_consumption").cast(pl.Float64).fill_null(0).round(2).cast(pl.Utf8),
                    pl.lit(" units/day. Reorder now to avoid stockout before delivery."),
                ],
                separator="",
            )
        )
        .otherwise(
            pl.when(pl.col("covered"))
            .then(
                pl.when(pl.col("needs_attention"))
                .then(pl.lit("Covered (PO or expected arrival) but marginal; monitor and consider attention."))
                .otherwise(pl.lit("Covered (PO or expected arrival); no reorder needed."))
            )
            .when(pl.col("days_to_stockout").is_not_null() & (pl.col("days_to_stockout") > 0))
            .then(
                pl.concat_str(
                    [
                        pl.lit("No reorder needed: time to stockout ("),
                        stockout_days_str,
                        pl.lit(" days) exceeds lead time ("),
                        lead_days_str,
                        pl.lit(" days)."),
                    ],
                    separator="",
                )
            )
            .otherwise(pl.lit(""))
            .fill_null("")
        )
        .fill_null("")
        .alias("why_reorder")
    )

    # Fill nulls and select final columns
    result = result.with_columns(
        [
            pl.col("recommend_reorder").fill_null(False),
            pl.col("needs_attention").fill_null(False),
            pl.col("part_lead_time").fill_null(0.0),
            pl.col("urgency_score").fill_null(0.0),
            pl.col("severity_score").fill_null(0.0),
            pl.col("reorder_priority").fill_null(0.0),
            pl.col("gap_days_lead_minus_stockout").fill_null(0),
            pl.col("days_to_stockout_lower_95ci").fill_null(pl.col("days_to_stockout")),
            pl.col("days_to_stockout_upper_95ci").fill_null(pl.col("days_to_stockout")),
            pl.col("avg_daily_consumption").alias("consumption_units_per_day"),
            pl.col("consumption_last_date").alias("last_available_consumption_date"),
            pl.col("consumption_data_quality_score").fill_null(0.0),
            pl.col("consumption_confidence_level").fill_null("insufficient"),
            pl.col("has_sufficient_consumption_data").fill_null(False),
            pl.col("backorder_dollar_value").fill_null(0.0),
        ]
    )
    result = result.with_columns(
        [
            pl.col("total_availability").fill_null(0).cast(pl.Int64),
            pl.col("quantity_available").fill_null(pl.col("total_availability")).cast(pl.Int64),
            pl.col("consumption_units_per_day").fill_null(0.0),
            pl.col("last_available_consumption_date").fill_null(""),
        ]
    )
    # Ensure days_to_stockout column exists (alias of days_until_stockout for backward compatibility)
    result = result.with_columns(pl.col("days_until_stockout").alias("days_to_stockout"))
    result = result.select(
        [
            "part_number",
            "location",
            "recommend_reorder",
            "why_reorder",
            "needs_attention",
            "urgency_band",
            "urgency_score",
            "severity_score",
            "reorder_priority",
            "backorder_dollar_value",
            "quantity_available",
            "total_availability",
            "days_to_stockout",
            "days_until_stockout",
            "days_to_stockout_lower_95ci",
            "days_to_stockout_upper_95ci",
            "part_lead_time",
            "gap_days_lead_minus_stockout",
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
