"""Calculate expected arrival coverage dimension.

Checks if expected PO arrivals will cover demand between now and arrival per location.

Design Rationale:
- Validates whether scheduled PO arrivals are sufficient to cover demand until they arrive.
  This is a forward-looking check that helps identify gaps before they become critical.
- Focuses on expected arrivals (from PurchaseOrderDetails) rather than outstanding POs,
  providing visibility into scheduled inventory.
- Location-specific because arrival dates, quantities, and consumption rates vary by location.

Coverage marginal (coverage_marginal):
  True when coverage_ratio is in [0.95, 1.05]. This flags "barely covered" or "barely short"
  situations where small changes in demand or arrival quantity can flip the outcome (covered vs
  not). Downstream (e.g. reorder recommendation) can treat these differently from clearly
  adequate (ratio >> 1) or clearly short (ratio << 1).
  Example: ratio = 1.02 → will_cover_demand True but coverage_marginal True → "covered but
  tight; monitor or top up." Example: ratio = 0.98 → will_cover_demand False, coverage_marginal
  True → "slightly short; small increase in order or earlier arrival could fix."
"""

import logging
from datetime import datetime

import polars as pl

LOGGER = logging.getLogger(__name__)


def calculate_expected_arrival_coverage(
    time_to_stockout_df: pl.DataFrame,
    sales_backorders_df: pl.DataFrame,
    consumption_df: pl.DataFrame,
    supplier_reliability_df: pl.DataFrame | None = None,
) -> pl.DataFrame:
    """Calculate expected arrival coverage per part per location.
    
    Checks if expected PO arrivals will cover demand between now and arrival. This is a
    forward-looking validation that helps identify coverage gaps before they become critical.
    
    Design Rationale:
    - Forward-Looking Validation: Unlike PO coverage adequacy (which checks existing POs),
      this dimension focuses on scheduled arrivals from PurchaseOrderDetails. This provides
      visibility into whether scheduled inventory is sufficient.
    - Coverage Calculation: Compares expected arrival quantity against projected consumption
      until arrival. Will cover if: `arrival_quantity >= consumption_until_arrival`
    - Consumption Projection: Uses average daily consumption to project consumption until
      arrival, accounting for the time gap between now and when inventory arrives.
    - Coverage Ratio: Provides a ratio (arrival quantity / consumption) for easy interpretation.
      Ratio >= 1.0 means will cover, < 1.0 means insufficient.
    - Location-Specific: Coverage is per location because:
      * Arrival dates and quantities may vary by location
      * Consumption rates vary by location
      * Coverage needs are location-specific
    
    Args:
        time_to_stockout_df: Polars DataFrame from time_to_stockout dimension.
            Expected columns: part_number, location, days_to_stockout, quantity_available.
        sales_backorders_df: Polars DataFrame from raw_sales_backorders asset.
            Expected columns: PartNumber, Location, PurchaseOrderDetails.
        consumption_df: Polars DataFrame from consumption_per_part_location dimension.
            Expected columns: part_number, location, avg_daily_consumption,
            avg_daily_consumption_lower_95ci, avg_daily_consumption_upper_95ci,
            data_quality_score, confidence_level, has_sufficient_data.
        supplier_reliability_df: Optional DataFrame from supplier_reliability_per_location.
            When provided, reliability_score (0-100) per part-location is used to widen
            consumption uncertainty: lower reliability → more conservative "will cover"
            check (effective_consumption_upper_95ci = upper_95ci * (2 - reliability/100)).
            
    Returns:
        Polars DataFrame with columns:
            - part_number: Part number
            - location: Location code
            - will_cover_demand: Boolean indicating if expected arrivals will cover demand
            - days_until_arrival: Days until first expected arrival
            - arrival_quantity: Total quantity expected to arrive
            - consumption_until_arrival: Expected consumption until arrival
            - consumption_until_arrival_lower_95ci: Lower bound of 95% CI (worst case)
            - consumption_until_arrival_upper_95ci: Upper bound of 95% CI (best case)
            - coverage_ratio: Ratio of arrival quantity to consumption (>=1.0 = will cover)
            - coverage_marginal: True when ratio in [0.95, 1.05]. See module docstring for explanation and examples.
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
                "will_cover_demand": pl.Boolean,
                "days_until_arrival": pl.Int64,
                "arrival_quantity": pl.Int64,
                "consumption_until_arrival": pl.Float64,
                "consumption_until_arrival_lower_95ci": pl.Float64,
                "consumption_until_arrival_upper_95ci": pl.Float64,
                "effective_consumption_upper_95ci": pl.Float64,
                "coverage_ratio": pl.Float64,
                "coverage_marginal": pl.Boolean,
                "consumption_data_quality_score": pl.Float64,
                "consumption_confidence_level": pl.Utf8,
                "has_sufficient_consumption_data": pl.Boolean,
            }
        )
    
    # Extract expected arrival dates and quantities from PurchaseOrderDetails
    def extract_expected_arrivals(po_details_list: list) -> list[dict]:
        """Extract expected arrival dates and quantities from PurchaseOrderDetails."""
        arrivals = []
        if not po_details_list:
            return arrivals
        
        for po in po_details_list:
            if not isinstance(po, dict):
                continue
            
            expected_arrivals = po.get("ExpectedArrivalDates", [])
            
            if not expected_arrivals:
                continue
            
            for arrival in expected_arrivals:
                if isinstance(arrival, dict):
                    arrival_date = arrival.get("ExpectedArrivalDate")
                    arrival_qty_str = arrival.get("ExpectedArrivalQty", "0")
                    
                    # Parse quantity
                    try:
                        arrival_qty = int(float(arrival_qty_str.replace(",", "")))
                    except (ValueError, TypeError):
                        arrival_qty = 0
                    
                    if arrival_date and arrival_qty > 0:
                        arrivals.append({
                            "arrival_date": arrival_date,
                            "arrival_quantity": arrival_qty,
                        })
        
        return arrivals
    
    # Process expected arrivals for each part-location
    arrival_data = []
    for row in sales_backorders_df.iter_rows(named=True):
        part_number = row["PartNumber"]
        location = row["Location"]
        po_details = row.get("PurchaseOrderDetails", [])
        
        arrivals = extract_expected_arrivals(po_details)
        for arrival in arrivals:
            arrival_data.append({
                "PartNumber": part_number,
                "Location": location,
                "arrival_date": arrival["arrival_date"],
                "arrival_quantity": arrival["arrival_quantity"],
            })
    
    if arrival_data:
        arrivals_df = pl.DataFrame(arrival_data)
        
        # Aggregate by part-location: sum quantities, get earliest arrival
        expected_arrivals = (
            arrivals_df.with_columns(
                [
                    # Calculate days until arrival
                    pl.col("arrival_date")
                    .map_elements(
                        lambda d: (
                            datetime.strptime(d, "%Y-%m-%d").date() - datetime.now().date()
                        ).days
                        if d
                        else None,
                        return_dtype=pl.Int64,
                    )
                    .alias("days_until_arrival"),
                ]
            )
            .group_by(["PartNumber", "Location"])
            .agg(
                [
                    pl.col("arrival_quantity").sum().alias("arrival_quantity"),
                    pl.col("days_until_arrival").min().alias("days_until_arrival"),
                ]
            )
        )
    else:
        expected_arrivals = pl.DataFrame(
            schema={
                "PartNumber": pl.Utf8,
                "Location": pl.Utf8,
                "days_until_arrival": pl.Int64,
                "arrival_quantity": pl.Int64,
            }
        )
    
    # Join with time_to_stockout and consumption
    result = time_to_stockout_df.join(
        expected_arrivals.with_columns(
            [
                pl.col("PartNumber").alias("part_number"),
                pl.col("Location").alias("location"),
            ]
        ).select(["part_number", "location", "days_until_arrival", "arrival_quantity"]),
        on=["part_number", "location"],
        how="left",
    ).join(
        consumption_df.select([
            "part_number",
            "location",
            "avg_daily_consumption",
            "avg_daily_consumption_lower_95ci",
            "avg_daily_consumption_upper_95ci",
        ]),
        on=["part_number", "location"],
        how="left",
    )
    
    # Calculate consumption until arrival and prediction intervals
    result = result.with_columns(
        [
            # Expected consumption until arrival
            pl.when(
                (pl.col("days_until_arrival").is_not_null())
                & (pl.col("days_until_arrival") > 0)
                & (pl.col("avg_daily_consumption").is_not_null())
                & (pl.col("avg_daily_consumption") > 0)
            )
            .then(pl.col("days_until_arrival") * pl.col("avg_daily_consumption"))
            .otherwise(0.0)
            .alias("consumption_until_arrival"),
            # Lower bound: worst case (higher consumption)
            pl.when(
                (pl.col("days_until_arrival").is_not_null())
                & (pl.col("days_until_arrival") > 0)
                & (pl.col("avg_daily_consumption_upper_95ci").is_not_null())
                & (pl.col("avg_daily_consumption_upper_95ci") > 0)
            )
            .then(pl.col("days_until_arrival") * pl.col("avg_daily_consumption_upper_95ci"))
            .otherwise(0.0)
            .alias("consumption_until_arrival_lower_95ci"),
            # Upper bound: best case (lower consumption)
            pl.when(
                (pl.col("days_until_arrival").is_not_null())
                & (pl.col("days_until_arrival") > 0)
                & (pl.col("avg_daily_consumption_lower_95ci").is_not_null())
                & (pl.col("avg_daily_consumption_lower_95ci") > 0)
            )
            .then(pl.col("days_until_arrival") * pl.col("avg_daily_consumption_lower_95ci"))
            .otherwise(0.0)
            .alias("consumption_until_arrival_upper_95ci"),
        ]
    )
    
    # Optional: join supplier reliability to widen consumption uncertainty (arrival risk)
    if supplier_reliability_df is not None and not supplier_reliability_df.is_empty() and "reliability_score" in supplier_reliability_df.columns:
        rel_agg = supplier_reliability_df.group_by(["part_number", "location"]).agg(
            pl.col("reliability_score").mean().alias("reliability_score")
        )
        result = result.join(rel_agg, on=["part_number", "location"], how="left")
        result = result.with_columns(pl.col("reliability_score").fill_null(100.0))
    else:
        result = result.with_columns(pl.lit(100.0).alias("reliability_score"))

    # Effective upper bound: widen consumption uncertainty when supplier reliability is low (factor 2 - reliability/100)
    result = result.with_columns(
        (
            pl.col("consumption_until_arrival_upper_95ci")
            * (2.0 - pl.col("reliability_score") / 100.0)
        ).alias("effective_consumption_upper_95ci")
    )

    # Calculate coverage ratio (point estimate, for display)
    result = result.with_columns(
        [
            pl.when(pl.col("consumption_until_arrival") > 0)
            .then(pl.col("arrival_quantity").fill_null(0) / pl.col("consumption_until_arrival"))
            .otherwise(pl.lit(float("inf")))
            .alias("coverage_ratio"),
        ]
    )
    
    # Determine if arrivals will cover demand (use effective_consumption_upper for reliability-adjusted uncertainty)
    # Will cover if: arrival_quantity >= effective_consumption_upper_95ci (conservative when reliability low)
    result = result.with_columns(
        [
            (
                (pl.col("arrival_quantity").fill_null(0) >= pl.col("effective_consumption_upper_95ci"))
                & (pl.col("days_until_arrival").is_not_null())
                & (pl.col("days_until_arrival") > 0)
                & (
                    (pl.col("days_to_stockout").is_null())
                    | (pl.col("days_to_stockout") > 0)
                )
            ).alias("will_cover_demand"),
            # Marginal when ratio near 1.0 (nonlinear risk)
            (
                (pl.col("coverage_ratio") >= 0.95)
                & (pl.col("coverage_ratio") <= 1.05)
                & (pl.col("arrival_quantity").fill_null(0) > 0)
                & (pl.col("consumption_until_arrival").fill_null(0) > 0)
            ).alias("coverage_marginal"),
        ]
    )
    
    # Fill nulls and select final columns
    # Note: consumption quality columns come from time_to_stockout_df (already renamed)
    # Handle case where quality columns might not exist (e.g., in tests)
    fill_columns = [
        pl.col("arrival_quantity").fill_null(0),
        pl.col("days_until_arrival").fill_null(0),
        pl.col("consumption_until_arrival").fill_null(0.0),
        pl.col("consumption_until_arrival_lower_95ci").fill_null(pl.col("consumption_until_arrival")),
        pl.col("consumption_until_arrival_upper_95ci").fill_null(pl.col("consumption_until_arrival")),
        pl.col("effective_consumption_upper_95ci").fill_null(pl.col("consumption_until_arrival")),
        pl.col("coverage_ratio").fill_null(0.0),
        pl.col("will_cover_demand").fill_null(False),
        pl.col("coverage_marginal").fill_null(False),
    ]
    
    # Add quality columns if they exist, otherwise create them with defaults
    if "consumption_data_quality_score" in result.columns:
        fill_columns.append(pl.col("consumption_data_quality_score").fill_null(0.0))
    else:
        fill_columns.append(pl.lit(0.0).alias("consumption_data_quality_score"))
    
    if "consumption_confidence_level" in result.columns:
        fill_columns.append(pl.col("consumption_confidence_level").fill_null("insufficient"))
    else:
        fill_columns.append(pl.lit("insufficient").alias("consumption_confidence_level"))
    
    if "has_sufficient_consumption_data" in result.columns:
        fill_columns.append(pl.col("has_sufficient_consumption_data").fill_null(False))
    else:
        fill_columns.append(pl.lit(False).alias("has_sufficient_consumption_data"))
    
    result = result.with_columns(fill_columns)
    
    # Select final columns
    result = result.select(
        [
            "part_number",
            "location",
            "will_cover_demand",
            "days_until_arrival",
            "arrival_quantity",
            "consumption_until_arrival",
            "consumption_until_arrival_lower_95ci",
            "consumption_until_arrival_upper_95ci",
            "effective_consumption_upper_95ci",
            "coverage_ratio",
            "coverage_marginal",
            "consumption_data_quality_score",
            "consumption_confidence_level",
            "has_sufficient_consumption_data",
        ]
    )
    
    LOGGER.info(
        "Calculated expected arrival coverage for %d part-location combinations",
        len(result),
    )
    
    return result
