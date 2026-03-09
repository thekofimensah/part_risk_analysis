"""Calculate backorder impact severity dimension.

Calculates severity of backorders based on dollar value, customer type, fill rate,
and location priority. When location_priority is provided, the same backorder dollar
amount is weighted higher at higher-priority locations (priority as input to severity).

Alternative design (suggested improvement): use severity as input to priority instead
(e.g. "locations with high backorder severity get higher priority"). See docs/SUGGESTED_IMPROVEMENTS.md.
"""

import logging

import polars as pl

LOGGER = logging.getLogger(__name__)


def calculate_backorder_impact_severity(
    sales_backorders_df: pl.DataFrame,
    location_priority_df: pl.DataFrame | None = None,
) -> pl.DataFrame:
    """Calculate backorder impact severity per part per location.
    
    Calculates severity score based on:
    - Backorder dollar value (higher = higher severity)
    - Customer type (different customer types have different impact)
    - Order fill rate (lower = higher severity)
    - Quantity backordered (magnitude of shortage)
    - Location priority (optional): when provided, same dollar amount is weighted
      higher at higher-priority locations (severity_score scaled by 0.7 + 0.3 * priority_score/100).
    
    Args:
        sales_backorders_df: Polars DataFrame from raw_sales_backorders asset.
            Expected columns: PartNumber, Location, BackOrderDollarAmount, CustomerType,
            OrderFillRate, QuantityBackOrdered.
        location_priority_df: Optional DataFrame from location_priority dimension.
            When provided, must have columns part_number, location, priority_score (0-100).
            Used to weight severity by location priority (higher priority → higher severity).
            
    Returns:
        Polars DataFrame with columns:
            - part_number: Part number
            - location: Location code
            - severity_score: Severity score (0-100, higher = more severe)
            - backorder_dollar_value: Total backorder dollar value at location
            - customer_type: Primary customer type at location
            - fill_rate: Average order fill rate (0.0-1.0)
            - quantity_backordered: Total quantity backordered
    """
    if sales_backorders_df.is_empty():
        LOGGER.warning("Empty sales_backorders DataFrame provided")
        return pl.DataFrame(
            schema={
                "part_number": pl.Utf8,
                "location": pl.Utf8,
                "severity_score": pl.Float64,
                "backorder_dollar_value": pl.Float64,
                "customer_type": pl.Utf8,
                "fill_rate": pl.Float64,
                "quantity_backordered": pl.Int64,
            }
        )
    
    # Parse BackOrderDollarAmount (stored as text, may contain numeric values)
    def parse_dollar_amount(val: str | float | None) -> float:
        """Parse dollar amount from string or return float value."""
        if val is None:
            return 0.0
        if isinstance(val, (int, float)):
            return float(val)
        if isinstance(val, str):
            cleaned = val.replace("$", "").replace(",", "").strip()
            try:
                return float(cleaned)
            except (ValueError, TypeError):
                return 0.0
        return 0.0
    
    # Customer type severity weights (higher = more severe impact)
    customer_severity_weights = {
        "Domestic": 1.0,
        "Export": 1.8,  # Export customers often have higher impact
        "Canada": 1.3,
        "Mexico": 1.3,
    }
    
    # Aggregate backorders by part-location
    backorders_agg = (
        sales_backorders_df.group_by(["PartNumber", "Location"])
        .agg(
            [
                # Sum dollar amounts
                pl.col("BackOrderDollarAmount")
                .map_elements(parse_dollar_amount, return_dtype=pl.Float64)
                .sum()
                .alias("backorder_dollar_value"),
                # Sum quantities
                pl.col("QuantityBackOrdered").sum().alias("quantity_backordered"),
                # Average fill rate
                pl.col("OrderFillRate").mean().alias("fill_rate"),
                # Most common customer type
                pl.col("CustomerType").mode().first().alias("customer_type"),
            ]
        )
    )
    
    # Calculate severity components
    result = backorders_agg.with_columns(
        [
            # Customer type severity weight
            pl.col("customer_type")
            .map_elements(
                lambda ct: customer_severity_weights.get(ct, 1.0) if ct else 1.0,
                return_dtype=pl.Float64,
            )
            .alias("customer_severity_weight"),
        ]
    )
    
    # Calculate severity score (0-100 scale)
    # Dollar value component (up to 40 points)
    max_dollar_value = result["backorder_dollar_value"].max()
    max_dollar_value = max(max_dollar_value, 1.0)  # Ensure at least 1.0
    dollar_score = (
        (pl.col("backorder_dollar_value") / max_dollar_value) * 40
    ).clip(0, 40)
    
    # Customer type severity (up to 25 points)
    customer_score = ((pl.col("customer_severity_weight") - 1.0) / 0.8) * 25
    
    # Fill rate impact (lower fill rate = higher severity, up to 25 points)
    fill_rate_score = (1.0 - pl.col("fill_rate")) * 25
    
    # Quantity component (up to 10 points, normalized)
    max_quantity = result["quantity_backordered"].max()
    max_quantity = max(max_quantity, 1)  # Ensure at least 1
    quantity_score = (
        (pl.col("quantity_backordered") / max_quantity) * 10
    ).clip(0, 10)
    
    result = result.with_columns(
        [
            (dollar_score + customer_score + fill_rate_score + quantity_score)
            .clip(0, 100)
            .alias("severity_score"),
        ]
    )
    
    # Rename for join
    result = result.with_columns(
        [
            pl.col("PartNumber").alias("part_number"),
            pl.col("Location").alias("location"),
        ]
    )
    
    # Weight severity by location priority when provided (priority as input to severity)
    if location_priority_df is not None and not location_priority_df.is_empty() and "priority_score" in location_priority_df.columns:
        result = result.join(
            location_priority_df.select(["part_number", "location", "priority_score"]),
            on=["part_number", "location"],
            how="left",
        )
        # Scale severity: 0.7 + 0.3 * (priority_score/100) so high-priority locations get full severity
        result = result.with_columns(
            (
                pl.col("severity_score")
                * (0.7 + 0.3 * pl.col("priority_score").fill_null(50) / 100.0)
            ).clip(0, 100).alias("severity_score")
        )
        result = result.drop("priority_score")
    
    result = result.select(
        [
            "part_number",
            "location",
            "severity_score",
            "backorder_dollar_value",
            "customer_type",
            "fill_rate",
            "quantity_backordered",
        ]
    )
    
    LOGGER.info(
        "Calculated backorder impact severity for %d part-location combinations",
        len(result),
    )
    
    return result
