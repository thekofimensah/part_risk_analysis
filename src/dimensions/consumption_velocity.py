"""Calculate consumption velocity dimension.

Calculates monthly consumption rate and trend (increasing/decreasing) per part per location.

Design Rationale:
- This dimension complements the consumption dimension by identifying trends in consumption
  patterns, not just average rates. This helps identify parts with accelerating or decelerating
  demand, which is critical for proactive inventory management.
- Uses a 3-month rolling window for trend detection to balance responsiveness to recent changes
  with stability (avoiding false signals from single-month fluctuations).
- 10% threshold for trend classification (increasing/decreasing) provides a meaningful change
  signal while filtering out minor variations.
- Location-specific calculation ensures trend analysis accounts for location-specific demand patterns.
"""

import logging

import polars as pl

LOGGER = logging.getLogger(__name__)


def calculate_consumption_velocity(sales_history_df: pl.DataFrame) -> pl.DataFrame:
    """Calculate consumption velocity per part per location.
    
    Calculates monthly consumption rate and trend (increasing/decreasing) based on
    historical sales data. This dimension identifies parts with accelerating or
    decelerating demand patterns, which is critical for proactive inventory management.
    
    Design Rationale:
    - Trend Detection: Compares recent 3-month average vs previous 3-month average to
      identify consumption acceleration or deceleration. This helps predict future
      demand changes before they become critical.
    - 10% Threshold: Uses 10% change threshold to distinguish meaningful trends from
      normal variation, reducing false signals while capturing significant shifts.
    - Rolling Window: 3-month windows balance responsiveness to recent changes with
      stability against single-month anomalies.
    - Location-Specific: Trends are calculated per location to account for location-specific
      demand patterns (e.g., regional seasonality, local market conditions).
    
    Args:
        sales_history_df: Polars DataFrame from raw_sales_history asset.
            Expected columns: PartNumber, Location, Quantity, Date.
            Date should be in YYYY-MM-DD format (month-end dates).
            
    Returns:
        Polars DataFrame with columns:
            - part_number: Part number
            - location: Location code
            - avg_monthly_consumption: Average monthly consumption across all months
            - consumption_trend: Trend indicator ("increasing", "decreasing", "stable", "insufficient_data")
            - num_months: Number of months with consumption data
            - first_date: First date with consumption
            - last_date: Last date with consumption
            - recent_avg_consumption: Average consumption in last 3 months (if available)
            - previous_avg_consumption: Average consumption in 3 months before that (if available)
            - trend_slope: Approximate slope (units/month) positive=increasing, negative=decreasing (Section 2)
            - trend_confidence: "high" (≥6 months), "medium" (4-5), "low" (2-3), "insufficient" (<2) (Section 2)
            - demand_shift: True when recent mean deviates from historical beyond 2× or 0.5× (Section 2)
    """
    if sales_history_df.is_empty():
        LOGGER.warning("Empty sales_history DataFrame provided")
        return pl.DataFrame(
            schema={
                "part_number": pl.Utf8,
                "location": pl.Utf8,
                "avg_monthly_consumption": pl.Float64,
                "consumption_trend": pl.Utf8,
                "num_months": pl.Int64,
                "first_date": pl.Utf8,
                "last_date": pl.Utf8,
                "recent_avg_consumption": pl.Float64,
                "previous_avg_consumption": pl.Float64,
                "trend_slope": pl.Float64,
                "trend_confidence": pl.Utf8,
                "demand_shift": pl.Boolean,
            }
        )
    
    # Filter for positive quantities only
    sales_df = sales_history_df.filter(pl.col("Quantity") > 0)
    
    if sales_df.is_empty():
        LOGGER.warning("No positive quantities in sales_history DataFrame")
        return pl.DataFrame(
            schema={
                "part_number": pl.Utf8,
                "location": pl.Utf8,
                "avg_monthly_consumption": pl.Float64,
                "consumption_trend": pl.Utf8,
                "num_months": pl.Int64,
                "first_date": pl.Utf8,
                "last_date": pl.Utf8,
                "recent_avg_consumption": pl.Float64,
                "previous_avg_consumption": pl.Float64,
                "trend_slope": pl.Float64,
                "trend_confidence": pl.Utf8,
                "demand_shift": pl.Boolean,
            }
        )
    
    # Aggregate by part, location, and date (sum across all types)
    monthly_consumption = (
        sales_df.group_by(["PartNumber", "Location", "Date"])
        .agg(pl.col("Quantity").sum().alias("monthly_quantity"))
        .sort(["PartNumber", "Location", "Date"])
    )
    
    # Calculate basic stats per part-location
    basic_stats = (
        monthly_consumption.group_by(["PartNumber", "Location"])
        .agg(
            [
                pl.col("monthly_quantity").mean().alias("avg_monthly_consumption"),
                pl.col("Date").count().alias("num_months"),
                pl.col("Date").min().alias("first_date"),
                pl.col("Date").max().alias("last_date"),
            ]
        )
    )
    
    # Calculate trend by processing each part-location group
    result_rows = []
    for part_loc in basic_stats.iter_rows(named=True):
        part_number = part_loc["PartNumber"]
        location = part_loc["Location"]
        
        # Get monthly data for this part-location
        part_loc_data = monthly_consumption.filter(
            (pl.col("PartNumber") == part_number) & (pl.col("Location") == location)
        ).sort("Date")
        
        num_months = part_loc["num_months"]
        quantities = part_loc_data["monthly_quantity"].to_list()
        
        # Calculate trend, trend_slope, trend_confidence, demand_shift (Section 2)
        trend_slope: float | None = None
        trend_confidence = "insufficient" if num_months < 2 else "low"
        demand_shift = False

        if num_months < 2:
            trend = "insufficient_data"
            recent_avg = None
            previous_avg = None
        else:
            # Trend confidence from sample size
            if num_months >= 6:
                trend_confidence = "high"
            elif num_months >= 4:
                trend_confidence = "medium"

            # Calculate recent average (last 3 months) and previous
            if num_months >= 3:
                recent_avg = sum(quantities[-3:]) / 3
                if num_months >= 6:
                    previous_avg = sum(quantities[-6:-3]) / 3
                elif num_months > 3:
                    previous_avg = sum(quantities[:-3]) / (num_months - 3)
                else:
                    previous_avg = float(quantities[0])
            else:
                recent_avg = float(quantities[-1])
                previous_avg = float(quantities[0])

            # Slope: (recent - previous) per 3-month period, in units/month
            n_periods = 3.0
            trend_slope = (float(recent_avg) - float(previous_avg)) / n_periods

            # Determine trend (10% threshold)
            if recent_avg > previous_avg * 1.1:
                trend = "increasing"
            elif recent_avg < previous_avg * 0.9:
                trend = "decreasing"
            else:
                trend = "stable"

            # Demand shift: recent deviates from historical beyond 2× or 0.5×
            historical_avg = part_loc["avg_monthly_consumption"]
            if historical_avg and historical_avg > 0 and recent_avg is not None:
                ratio = recent_avg / historical_avg
                demand_shift = ratio >= 2.0 or ratio <= 0.5

        result_rows.append({
            "part_number": part_number,
            "location": location,
            "avg_monthly_consumption": part_loc["avg_monthly_consumption"],
            "consumption_trend": trend,
            "num_months": num_months,
            "first_date": part_loc["first_date"],
            "last_date": part_loc["last_date"],
            "recent_avg_consumption": recent_avg,
            "previous_avg_consumption": previous_avg,
            "trend_slope": trend_slope,
            "trend_confidence": trend_confidence,
            "demand_shift": demand_shift,
        })
    
    result = pl.DataFrame(result_rows)
    result = result.with_columns(pl.col("trend_slope").fill_null(0.0))

    LOGGER.info(
        "Calculated consumption velocity for %d part-location combinations",
        len(result),
    )
    
    return result
