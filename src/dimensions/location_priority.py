"""Calculate location priority dimension.

Calculates priority score based on backorder dollar value, customer type, and order fill rate per location.
"""

import logging

import polars as pl

LOGGER = logging.getLogger(__name__)


def calculate_location_priority(
    sales_backorders_df: pl.DataFrame, parts_out_of_stock_df: pl.DataFrame | None = None
) -> pl.DataFrame:
    """Calculate location priority per part per location.
    
    Calculates a priority score based on:
    - Backorder dollar value (higher = higher priority)
    - Customer type (Domestic, Export, Canada, Mexico - different weights)
    - Order fill rate (lower = higher priority/urgency)
    - Stockout status (if parts_out_of_stock is provided)
    
    Args:
        sales_backorders_df: Polars DataFrame from raw_sales_backorders asset.
            Expected columns: PartNumber, Location, BackOrderDollarAmount, CustomerType,
            OrderFillRate, QuantityBackOrdered.
        parts_out_of_stock_df: Optional DataFrame from parts_out_of_stock dimension.
            If provided, adds stockout status to priority calculation.
            
    Returns:
        Polars DataFrame with columns:
            - part_number: Part number
            - location: Location code
            - priority_score: Priority score (0-100, higher = more critical)
            - backorder_dollar_value: Total backorder dollar value at location
            - customer_type_priority: Customer type priority weight
            - fill_rate_impact: Impact of low fill rate on priority
            - quantity_backordered: Total quantity backordered
            - is_out_of_stock: Whether part is out of stock at location (if parts_out_of_stock provided)
    """
    if sales_backorders_df.is_empty():
        LOGGER.warning("Empty sales_backorders DataFrame provided")
        return pl.DataFrame(
            schema={
                "part_number": pl.Utf8,
                "location": pl.Utf8,
                "priority_score": pl.Float64,
                "backorder_dollar_value": pl.Float64,
                "customer_type_priority": pl.Float64,
                "fill_rate_impact": pl.Float64,
                "quantity_backordered": pl.Int64,
                "is_out_of_stock": pl.Boolean,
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
            # Remove currency symbols and commas
            cleaned = val.replace("$", "").replace(",", "").strip()
            try:
                return float(cleaned)
            except (ValueError, TypeError):
                return 0.0
        return 0.0
    
    # Customer type priority weights (higher = more critical)
    customer_weights = {
        "Domestic": 1.0,
        "Export": 1.5,
        "Canada": 1.2,
        "Mexico": 1.2,
    }
    
    # Aggregate backorders by part-location
    backorders_agg = (
        sales_backorders_df.group_by(["PartNumber", "Location"])
        .agg(
            [
                # Sum dollar amounts (parse from string)
                pl.col("BackOrderDollarAmount")
                .map_elements(parse_dollar_amount, return_dtype=pl.Float64)
                .sum()
                .alias("backorder_dollar_value"),
                # Sum quantities
                pl.col("QuantityBackOrdered").sum().alias("quantity_backordered"),
                # Average fill rate (lower = higher priority)
                pl.col("OrderFillRate").mean().alias("avg_fill_rate"),
                # Most common customer type (for priority weighting)
                pl.col("CustomerType").mode().first().alias("primary_customer_type"),
            ]
        )
    )
    
    # Calculate priority components
    result = backorders_agg.with_columns(
        [
            # Customer type priority weight
            pl.col("primary_customer_type")
            .map_elements(
                lambda ct: customer_weights.get(ct, 1.0) if ct else 1.0,
                return_dtype=pl.Float64,
            )
            .alias("customer_type_priority"),
            # Fill rate impact (inverse: lower fill rate = higher impact)
            # Fill rate of 0.5 means 50% impact, fill rate of 1.0 means 0% impact
            (1.0 - pl.col("avg_fill_rate")).alias("fill_rate_impact"),
        ]
    )
    
    # Calculate priority score (0-100 scale)
    # Normalize dollar value relative to max in dataset, then cap at 50 points
    # This ensures the highest dollar value gets 50 points, others scale proportionally
    max_dollar_value = result["backorder_dollar_value"].max()
    max_dollar_value = max(max_dollar_value, 1.0)  # Ensure at least 1.0 to avoid division by zero
    dollar_score = (
        (pl.col("backorder_dollar_value") / max_dollar_value) * 50
    ).clip(0, 50)
    
    # Customer type contributes up to 20 points
    # Weights: Domestic=1.0 (0 points), Export=1.5 (10 points), Canada/Mexico=1.2 (4 points)
    customer_score = (pl.col("customer_type_priority") - 1.0) * 20
    
    # Fill rate impact contributes up to 30 points
    # Lower fill rate = higher impact (e.g., 0.2 fill rate = 0.8 impact = 24 points)
    fill_rate_score = pl.col("fill_rate_impact") * 30
    
    result = result.with_columns(
        [
            (dollar_score + customer_score + fill_rate_score)
            .clip(0, 100)
            .alias("priority_score"),
        ]
    )
    
    # Join with parts_out_of_stock if provided
    if parts_out_of_stock_df is not None and not parts_out_of_stock_df.is_empty():
        result = result.join(
            parts_out_of_stock_df.select(["part_number", "location"]).with_columns(
                [pl.lit(True).alias("is_out_of_stock")]
            ),
            left_on=["PartNumber", "Location"],
            right_on=["part_number", "location"],
            how="left",
        ).with_columns([pl.col("is_out_of_stock").fill_null(False)])
    else:
        result = result.with_columns([pl.lit(False).alias("is_out_of_stock")])
    
    # Rename and select final columns
    result = result.with_columns(
        [
            pl.col("PartNumber").alias("part_number"),
            pl.col("Location").alias("location"),
        ]
    ).select(
        [
            "part_number",
            "location",
            "priority_score",
            "backorder_dollar_value",
            "customer_type_priority",
            "fill_rate_impact",
            "quantity_backordered",
            "is_out_of_stock",
        ]
    )
    
    LOGGER.info(
        "Calculated location priority for %d part-location combinations",
        len(result),
    )
    
    return result
