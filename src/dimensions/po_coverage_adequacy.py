"""Calculate PO coverage adequacy dimension.

Checks if existing PO covers demand gap until arrival per part per location.
All calculations are location-specific.

Design Rationale:
- Validates whether existing purchase orders are sufficient to cover demand until arrival.
  This prevents false confidence when POs exist but are insufficient.
- Combines outstanding PO quantities with expected arrival quantities to get total coverage.
- Location-specific because PO coverage needs vary by location (different consumption rates,
  different arrival dates, different inventory levels).

Coverage marginal (coverage_marginal):
  True when coverage_ratio is in [0.95, 1.05]. Flags "barely adequate" or "barely short" so
  downstream can treat them differently (e.g. "covered but marginal" → mark for attention, not
  reorder; "short but marginal" → small top-up may suffice). Example: ratio 1.03 → adequate
  but marginal; ratio 0.97 → inadequate but marginal.
"""

import logging
from datetime import datetime

import polars as pl

LOGGER = logging.getLogger(__name__)


def calculate_po_coverage_adequacy(
    time_to_stockout_df: pl.DataFrame,
    sales_backorders_df: pl.DataFrame,
    part_receipts_df: pl.DataFrame,
    consumption_df: pl.DataFrame,
    supplier_reliability_df: pl.DataFrame | None = None,
) -> pl.DataFrame:
    """Calculate PO coverage adequacy per part per location.
    
    Checks if existing purchase orders will cover the demand gap until arrival. This
    dimension validates whether existing POs are sufficient, preventing false confidence
    when POs exist but are inadequate.
    
    Design Rationale:
    - Coverage Calculation: Compares total PO quantity (outstanding + expected arrivals)
      against expected consumption until arrival. Coverage is adequate if:
      `total_po_quantity >= consumption_until_arrival`
    - Combines Multiple Sources: 
      * Outstanding PO quantity from part_receipts (already ordered, not yet received)
      * Expected arrival quantities from sales_backorders (scheduled arrivals)
      This provides a complete picture of incoming inventory.
    - Consumption Projection: Uses average daily consumption to project consumption
      until arrival, accounting for the time gap between now and when inventory arrives.
    - Coverage Ratio: Provides a ratio (PO quantity / consumption) for easy interpretation.
      Ratio >= 1.0 means adequate coverage, < 1.0 means insufficient.
    - Location-Specific: Coverage adequacy is per location because:
      * Consumption rates vary by location
      * PO arrival dates may vary by location
      * Inventory levels vary by location
      * Coverage needs are location-specific
    
    Args:
        time_to_stockout_df: Polars DataFrame from time_to_stockout dimension.
            Expected columns: part_number, location, days_to_stockout, quantity_available.
        sales_backorders_df: Polars DataFrame from raw_sales_backorders asset.
            Expected columns: PartNumber, Location, PurchaseOrderDetails.
        part_receipts_df: Polars DataFrame from raw_part_receipts asset.
            Expected columns: PartNumber, Location, QuantityRemaining.
        consumption_df: Polars DataFrame from consumption_per_part_location dimension.
            Expected columns: part_number, location, avg_daily_consumption,
            avg_daily_consumption_lower_95ci, avg_daily_consumption_upper_95ci,
            data_quality_score, confidence_level, has_sufficient_data.
        supplier_reliability_df: Optional DataFrame from supplier_reliability_per_location.
            When provided, reliability_score (0-100) widens consumption uncertainty for
            coverage_adequate (effective_consumption_upper_95ci = upper_95ci * (2 - reliability/100)).
            
    Returns:
        Polars DataFrame with columns:
            - part_number: Part number
            - location: Location code
            - coverage_adequate: Boolean indicating if PO coverage is adequate
            - outstanding_po_quantity: Total outstanding PO quantity
            - days_until_arrival: Days until first expected arrival
            - consumption_until_arrival: Expected consumption until arrival
            - consumption_until_arrival_lower_95ci: Lower bound of 95% CI (worst case)
            - consumption_until_arrival_upper_95ci: Upper bound of 95% CI (best case)
            - effective_consumption_upper_95ci: Reliability-adjusted upper bound (wider when supplier unreliable)
            - coverage_ratio: Ratio of PO quantity to consumption (>=1.0 = adequate)
            - coverage_marginal: True when ratio in [0.95, 1.05] (nonlinear risk near 1.0)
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
                "coverage_adequate": pl.Boolean,
                "outstanding_po_quantity": pl.Int64,
                "days_until_arrival": pl.Int64,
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
    
    # Get outstanding PO quantities from part_receipts
    # Since part_receipts may not have Location, we'll join with time_to_stockout
    # to get location-specific data. For now, group by PartNumber only,
    # then join with time_to_stockout which has location.
    outstanding_pos = (
        part_receipts_df.filter(pl.col("QuantityRemaining") > 0)
        .group_by(["PartNumber"])
        .agg(pl.col("QuantityRemaining").sum().alias("outstanding_po_quantity"))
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
            po_location = po.get("Location")
            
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
                            "po_location": po_location,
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
        
        # Get earliest arrival per part-location
        earliest_arrivals = (
            arrivals_df.sort("arrival_date")
            .group_by(["PartNumber", "Location"])
            .first()
            .with_columns(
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
                    # Sum arrival quantities
                    pl.col("arrival_quantity").alias("arrival_quantity"),
                ]
            )
        )
    else:
        earliest_arrivals = pl.DataFrame(
            schema={
                "PartNumber": pl.Utf8,
                "Location": pl.Utf8,
                "days_until_arrival": pl.Int64,
                "arrival_quantity": pl.Int64,
            }
        )
    
    # Join all data
    # outstanding_pos is grouped by PartNumber only (location not available in part_receipts)
    # We'll join on part_number and use location from time_to_stockout_df
    result = time_to_stockout_df.join(
        outstanding_pos.with_columns([
            pl.col("PartNumber").alias("part_number"),
        ]).select(["part_number", "outstanding_po_quantity"]),
        on=["part_number"],
        how="left",
    ).join(
        earliest_arrivals.with_columns(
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

    result = result.with_columns(
        (
            pl.col("consumption_until_arrival_upper_95ci")
            * (2.0 - pl.col("reliability_score") / 100.0)
        ).alias("effective_consumption_upper_95ci")
    )

    # Calculate total PO quantity (outstanding + expected arrivals)
    result = result.with_columns(
        [
            (
                pl.col("outstanding_po_quantity").fill_null(0)
                + pl.col("arrival_quantity").fill_null(0)
            ).alias("total_po_quantity"),
        ]
    )
    
    # Calculate coverage ratio (point estimate, for display)
    result = result.with_columns(
        [
            pl.when(pl.col("consumption_until_arrival") > 0)
            .then(pl.col("total_po_quantity") / pl.col("consumption_until_arrival"))
            .otherwise(pl.lit(float("inf")))
            .alias("coverage_ratio"),
        ]
    )
    
    # Determine if coverage is adequate (use effective_consumption_upper for reliability-adjusted check)
    # Only treat as adequate when arrival is in the future (days_until_arrival > 0); past-due does not "cover"
    result = result.with_columns(
        [
            (
                (pl.col("total_po_quantity") >= pl.col("effective_consumption_upper_95ci"))
                & (pl.col("days_to_stockout").is_not_null())
                & (pl.col("days_to_stockout") > 0)
                & (pl.col("total_po_quantity") > 0)
                & (pl.col("days_until_arrival").is_not_null())
                & (pl.col("days_until_arrival") > 0)
            ).alias("coverage_adequate"),
            # Marginal when ratio near 1.0 (nonlinear risk)
            (
                (pl.col("coverage_ratio") >= 0.95)
                & (pl.col("coverage_ratio") <= 1.05)
                & (pl.col("total_po_quantity") > 0)
            ).alias("coverage_marginal"),
        ]
    )
    
    # Fill nulls and select final columns
    # Quality columns come from time_to_stockout_df (already have consumption_ prefix)
    # They should already be in result since time_to_stockout_df is the left side of the first join
    # If they don't exist (e.g., in test data), create defaults
    fill_columns = [
        pl.col("outstanding_po_quantity").fill_null(0),
        pl.col("days_until_arrival").fill_null(0),
        pl.col("consumption_until_arrival").fill_null(0.0),
        pl.col("consumption_until_arrival_lower_95ci").fill_null(pl.col("consumption_until_arrival")),
        pl.col("consumption_until_arrival_upper_95ci").fill_null(pl.col("consumption_until_arrival")),
        pl.col("effective_consumption_upper_95ci").fill_null(pl.col("consumption_until_arrival")),
        pl.col("coverage_ratio").fill_null(0.0),
        pl.col("coverage_adequate").fill_null(False),
        pl.col("coverage_marginal").fill_null(False),
    ]
    
    # Add quality columns if they exist, otherwise create defaults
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
            "coverage_adequate",
            "coverage_marginal",
            "outstanding_po_quantity",
            "days_until_arrival",
            "consumption_until_arrival",
            "consumption_until_arrival_lower_95ci",
            "consumption_until_arrival_upper_95ci",
            "effective_consumption_upper_95ci",
            "coverage_ratio",
            "consumption_data_quality_score",
            "consumption_confidence_level",
            "has_sufficient_consumption_data",
        ]
    )
    
    LOGGER.info(
        "Calculated PO coverage adequacy for %d part-location combinations",
        len(result),
    )
    
    return result
