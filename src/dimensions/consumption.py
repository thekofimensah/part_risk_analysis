"""Consumption dimension: calculates average daily consumption per part per location.

This module provides functions to calculate consumption metrics from sales_history data.
The main function aggregates monthly consumption data to produce average daily consumption
rates per part number per location.

Design Rationale:
- Uses the full period from the earliest date (first_date) to today, not just the sum
  of days in months with data. This provides a true average daily rate over the entire
  period, accounting for months with zero consumption (which are still part of the
  time period).
- Location-specific calculation ensures consumption rates reflect location-specific
  demand patterns, which is critical for location-specific inventory planning.
- Filters negative quantities (returns/adjustments) to focus on actual consumption.
- Uses only Type = "All" (total movement for all types in that location). Other types
  (Domestic, International, Kits, etc.) are breakdowns that would double-count if
  summed with "All".

Example:
    >>> from src.dimensions.consumption import calculate_consumption_per_part_location
    >>> import polars as pl
    >>> 
    >>> df = pl.DataFrame({
    ...     "Date": ["2023-01-31", "2023-02-28"],
    ...     "PartNumber": ["PART1", "PART1"],
    ...     "Location": ["LOC1", "LOC1"],
    ...     "Quantity": [31, 28],
    ...     "Type": ["All", "All"],
    ... })
    >>> result = calculate_consumption_per_part_location(df)
    >>> # avg_daily_consumption = total_quantity / days_from_first_date_to_today
    >>> # Example: 59 / days_from_2023-01-31_to_today
"""

import logging
from datetime import datetime
from typing import Any

import polars as pl

from src.dimensions._statistical_utils import (
    calculate_data_quality_score,
    exponential_decay_weights,
    get_confidence_level,
    weighted_mean_confidence_interval,
)

LOGGER = logging.getLogger(__name__)


def calculate_days_in_month(date_str: str) -> int:
    """Calculate number of days in a month from a date string.
    
    Args:
        date_str: Date string in format YYYY-MM-DD (month-end date).
        
    Returns:
        Number of days in that month.
    """
    try:
        date = datetime.strptime(date_str, "%Y-%m-%d")
        # Since date is month-end, the day number is the number of days in that month
        # This handles leap years correctly (Feb 29 = 29 days, Feb 28 = 28 days)
        return date.day
    except ValueError:
        # Invalid date format or invalid date (e.g., Feb 29 in non-leap year)
        # Try to extract month and year and calculate properly
        try:
            parts = date_str.split("-")
            if len(parts) == 3:
                year = int(parts[0])
                month = int(parts[1])
                # Get last day of month by going to first of next month and subtracting 1
                if month == 12:
                    next_month = datetime(year + 1, 1, 1)
                else:
                    next_month = datetime(year, month + 1, 1)
                from datetime import timedelta
                last_day = next_month - timedelta(days=1)
                return last_day.day
        except Exception:
            pass
        LOGGER.warning("Failed to parse date %s, using default 30 days", date_str)
        return 30  # Default fallback
    except Exception as e:
        LOGGER.warning("Failed to parse date %s: %s, using default 30 days", date_str, e)
        return 30  # Default fallback


def calculate_consumption_per_part_location(
    sales_history_df: pl.DataFrame,
) -> pl.DataFrame:
    """Calculate average daily consumption per part per location.
    
    Calculates consumption from the earliest available date to today, providing
    a true average daily rate over the entire period (not just months with data).
    
    Design Rationale:
    - Full Period Calculation: Uses the full period from first_date to today, not just
      the sum of days in months with data. This provides a true average daily rate that
      accounts for months with zero consumption (which are still part of the time period).
      Example: If a part had consumption in Jan 2022 and Jan 2024, the average is
      calculated over the entire 2-year period, not just 62 days (31 + 31).
    - Location-Specific: Calculates per location because consumption rates vary
      significantly by location (regional demand, local market conditions, warehouse
      characteristics). This is essential for location-specific inventory planning.
    - Type = "All" only: Uses only rows where Type == "All" (total movement for all
      types in that location). Other types are breakdowns; including them would
      double-count against "All".
    - Filtering: Filters out negative quantities (returns/adjustments) and zero
      quantities to focus on actual consumption. Negative quantities represent returns
      or adjustments, not consumption.
    
    Args:
        sales_history_df: Polars DataFrame with sales_history data.
            Expected columns: Date, PartNumber, Location, Quantity, Type.
            
    Returns:
        Polars DataFrame with columns:
            - part_number: Part number
            - location: Location code
            - total_quantity: Total quantity consumed across all months with data
            - total_days: Total days from first_date to today (inclusive)
            - avg_daily_consumption: Average daily consumption (total_quantity / total_days)
            - avg_daily_consumption_lower_95ci: Lower bound of 95% confidence interval
            - avg_daily_consumption_upper_95ci: Upper bound of 95% confidence interval
            - consumption_std_error: Standard error of consumption estimate
            - num_months: Number of months with consumption data
            - first_date: First date with consumption
            - last_date: Last date with consumption
            - data_quality_score: Data quality score (0-100, higher = more reliable)
            - confidence_level: Confidence level ("high", "medium", "low", "low_precision", "insufficient")
            - has_sufficient_data: Boolean indicating if sufficient data exists (≥3 months)
            - avg_daily_consumption_no_decay: Full-period average without recency decay (total_quantity/total_days); reference only; main estimate uses decay in avg_daily_consumption
            - used_borrow_strength: True when estimate used part/location priors for <3 months (sparse data)
            - consumption_trend: "increasing", "decreasing", "stable", or "insufficient_data" (from recent vs previous 3-month averages, 10% threshold)
            - trend_slope: Approximate slope (units/month); positive=increasing, negative=decreasing
            - trend_confidence: "high" (≥6 months), "medium" (4-5), "low" (2-3), "insufficient" (<2)
            - demand_shift: True when recent 3-month mean deviates from historical mean beyond 2× or 0.5×
    """
    if sales_history_df.is_empty():
        LOGGER.warning("Empty sales_history DataFrame provided")
        return pl.DataFrame(
            schema={
                "part_number": pl.Utf8,
                "location": pl.Utf8,
                "total_quantity": pl.Int64,
                "total_days": pl.Int64,
                "avg_daily_consumption": pl.Float64,
                "avg_daily_consumption_lower_95ci": pl.Float64,
                "avg_daily_consumption_upper_95ci": pl.Float64,
                "consumption_std_error": pl.Float64,
                "num_months": pl.Int64,
                "first_date": pl.Utf8,
                "last_date": pl.Utf8,
                "data_quality_score": pl.Float64,
                "confidence_level": pl.Utf8,
                "has_sufficient_data": pl.Boolean,
                "avg_daily_consumption_no_decay": pl.Float64,
                "recent_avg_daily_consumption": pl.Float64,
                "used_borrow_strength": pl.Boolean,
                "consumption_trend": pl.Utf8,
                "trend_slope": pl.Float64,
                "trend_confidence": pl.Utf8,
                "demand_shift": pl.Boolean,
            }
        )
    
    # Use only Type = "All" (total per location) to avoid double-counting with
    # Domestic, International, Kits, etc.
    if "Type" in sales_history_df.columns:
        df = sales_history_df.filter(pl.col("Type") == "All")
    else:
        df = sales_history_df
        LOGGER.warning(
            "sales_history has no 'Type' column; using all rows. "
            "Prefer Type='All' to avoid double-counting."
        )
    # Filter out negative quantities (returns/adjustments) and zero quantities
    df = df.filter(pl.col("Quantity") > 0)

    if df.is_empty():
        LOGGER.warning("No positive consumption quantities found")
        return pl.DataFrame(
            schema={
                "part_number": pl.Utf8,
                "location": pl.Utf8,
                "total_quantity": pl.Int64,
                "total_days": pl.Int64,
                "avg_daily_consumption": pl.Float64,
                "avg_daily_consumption_no_decay": pl.Float64,
                "avg_daily_consumption_lower_95ci": pl.Float64,
                "avg_daily_consumption_upper_95ci": pl.Float64,
                "consumption_std_error": pl.Float64,
                "num_months": pl.Int64,
                "first_date": pl.Utf8,
                "last_date": pl.Utf8,
                "data_quality_score": pl.Float64,
                "confidence_level": pl.Utf8,
                "has_sufficient_data": pl.Boolean,
                "recent_avg_daily_consumption": pl.Float64,
                "used_borrow_strength": pl.Boolean,
                "consumption_trend": pl.Utf8,
                "trend_slope": pl.Float64,
                "trend_confidence": pl.Utf8,
                "demand_shift": pl.Boolean,
            }
        )
    
    # Aggregate by PartNumber, Location, and Date (Type already filtered to "All")
    monthly_agg = (
        df.group_by(["PartNumber", "Location", "Date"])
        .agg(
            [
                pl.sum("Quantity").alias("monthly_quantity"),
            ]
        )
    )
    
    # Collect (Date, monthly_quantity) pairs per part-location for weighted CI and gap
    basic_stats = (
        monthly_agg.group_by(["PartNumber", "Location"])
        .agg(
            [
                pl.sum("monthly_quantity").alias("total_quantity"),
                pl.count("Date").alias("num_months"),
                pl.min("Date").alias("first_date"),
                pl.max("Date").alias("last_date"),
                pl.struct(["Date", "monthly_quantity"]).alias("date_qty_pairs"),
            ]
        )
    )

    # Calculate confidence intervals and data quality metrics per part-location
    result_rows: list[dict[str, Any]] = []
    for row in basic_stats.iter_rows(named=True):
        part_number = row["PartNumber"]
        location = row["Location"]
        total_quantity = row["total_quantity"]
        num_months = row["num_months"]
        first_date = row["first_date"]
        last_date = row["last_date"]
        date_qty_pairs = row["date_qty_pairs"]

        # Calculate total days from first_date to today
        first_date_obj = datetime.strptime(first_date, "%Y-%m-%d").date()
        total_days = (datetime.now().date() - first_date_obj).days + 1
        full_period_avg = total_quantity / total_days if total_days > 0 else 0.0

        # Sort pairs by date (ascending: oldest first) to get ordered (date, qty)
        pairs_list: list[tuple[str, float]] = []
        if date_qty_pairs is not None:
            if hasattr(date_qty_pairs, "to_list"):
                pairs_list = [(s["Date"], float(s["monthly_quantity"])) for s in date_qty_pairs.to_list() if s.get("Date") and s.get("monthly_quantity") is not None]
            elif isinstance(date_qty_pairs, list):
                pairs_list = [(s["Date"], float(s["monthly_quantity"])) for s in date_qty_pairs if s.get("Date") and s.get("monthly_quantity") is not None]
        pairs_list.sort(key=lambda x: x[0])

        # Gap between last two observations (gap-aware recency)
        days_gap_between_last_two: int | None = None
        if len(pairs_list) >= 2:
            d1 = datetime.strptime(pairs_list[-2][0], "%Y-%m-%d").date()
            d2 = datetime.strptime(pairs_list[-1][0], "%Y-%m-%d").date()
            days_gap_between_last_two = (d2 - d1).days

        # Daily rate per month and exponential decay weights (weighted estimates)
        daily_rates: list[float] = []
        for date_str, qty in pairs_list:
            days_in_mo = calculate_days_in_month(date_str)
            if days_in_mo > 0:
                daily_rates.append(float(qty) / days_in_mo)

        if len(daily_rates) >= 2:
            weights_list = exponential_decay_weights(len(daily_rates), half_life_months=6.0, most_recent_first=False)
            # pairs_list is oldest first; weights_list from exponential_decay_weights(most_recent_first=False) is [decay^(n-1), ..., decay^0] so last is 1 (most recent)
            values_series = pl.Series("v", daily_rates)
            weights_series = pl.Series("w", weights_list)
            mean_val, lower_ci, upper_ci, std_error = weighted_mean_confidence_interval(
                values_series, weights_series, confidence_level=0.95, use_effective_n=True
            )
            avg_daily_consumption = mean_val if mean_val is not None else full_period_avg
            lower_ci = lower_ci if lower_ci is not None else avg_daily_consumption
            upper_ci = upper_ci if upper_ci is not None else avg_daily_consumption
            std_error = std_error if std_error is not None else 0.0
        elif len(daily_rates) == 1:
            # Single month: keep backward compatibility with full-period average
            avg_daily_consumption = full_period_avg
            lower_ci = full_period_avg
            upper_ci = full_period_avg
            std_error = 0.0
        else:
            avg_daily_consumption = full_period_avg
            lower_ci = full_period_avg
            upper_ci = full_period_avg
            std_error = 0.0

        # recent_avg_daily_consumption (last 3 months)
        recent_avg_daily_consumption: float | None = None
        if len(pairs_list) >= 1:
            last_n = min(3, len(pairs_list))
            recent_pairs = pairs_list[-last_n:]
            recent_qty = sum(q for _, q in recent_pairs)
            recent_days = sum(calculate_days_in_month(d) for d, _ in recent_pairs)
            if recent_days > 0:
                recent_avg_daily_consumption = recent_qty / recent_days

        # Trend (from consumption velocity): increasing/decreasing/stable, slope, confidence, demand_shift
        quantities = [q for _, q in pairs_list]
        consumption_trend = "insufficient_data"
        trend_slope_val: float = 0.0
        trend_confidence = "insufficient" if num_months < 2 else "low"
        demand_shift = False
        if num_months >= 2:
            if num_months >= 6:
                trend_confidence = "high"
            elif num_months >= 4:
                trend_confidence = "medium"
            if num_months >= 3:
                recent_avg_mo = sum(quantities[-3:]) / 3.0
                if num_months >= 6:
                    previous_avg_mo = sum(quantities[-6:-3]) / 3.0
                elif num_months > 3:
                    previous_avg_mo = sum(quantities[:-3]) / (num_months - 3)
                else:
                    previous_avg_mo = float(quantities[0])
                trend_slope_val = (recent_avg_mo - previous_avg_mo) / 3.0
                if recent_avg_mo > previous_avg_mo * 1.1:
                    consumption_trend = "increasing"
                elif recent_avg_mo < previous_avg_mo * 0.9:
                    consumption_trend = "decreasing"
                else:
                    consumption_trend = "stable"
                historical_avg_mo = total_quantity / num_months if num_months else 0.0
                if historical_avg_mo > 0:
                    ratio = recent_avg_mo / historical_avg_mo
                    demand_shift = ratio >= 2.0 or ratio <= 0.5
            else:
                consumption_trend = "stable"
                recent_avg_mo = float(quantities[-1])
                previous_avg_mo = float(quantities[0])
                trend_slope_val = (recent_avg_mo - previous_avg_mo) / 3.0

        # Data quality score with gap-aware recency
        total_months_span = total_days / 30.44
        last_date_obj = datetime.strptime(last_date, "%Y-%m-%d").date()
        days_since_last = (datetime.now().date() - last_date_obj).days
        data_quality = calculate_data_quality_score(
            num_months_with_data=num_months,
            total_months_span=total_months_span,
            days_since_last_data=days_since_last,
            days_gap_between_last_two=days_gap_between_last_two,
        )

        confidence_level = get_confidence_level(num_months, min_months=3)
        has_sufficient_data = num_months >= 3

        result_rows.append({
            "part_number": part_number,
            "location": location,
            "total_quantity": total_quantity,
            "total_days": total_days,
            "avg_daily_consumption": avg_daily_consumption,
            "recent_avg_daily_consumption": recent_avg_daily_consumption,
            "avg_daily_consumption_no_decay": full_period_avg,
            "avg_daily_consumption_lower_95ci": lower_ci,
            "avg_daily_consumption_upper_95ci": upper_ci,
            "consumption_std_error": std_error,
            "num_months": num_months,
            "first_date": first_date,
            "last_date": last_date,
            "data_quality_score": data_quality,
            "confidence_level": confidence_level,
            "has_sufficient_data": has_sufficient_data,
            "used_borrow_strength": False,
            "consumption_trend": consumption_trend,
            "trend_slope": trend_slope_val,
            "trend_confidence": trend_confidence,
            "demand_shift": demand_shift,
        })

    result = pl.DataFrame(result_rows)

    # Borrow strength: part-level and location-level priors for <3 months
    part_prior: dict[str, float] = {}
    location_prior: dict[str, float] = {}
    sufficient = result.filter(pl.col("num_months") >= 3)
    if len(sufficient) > 0:
        part_prior = (
            sufficient.group_by("part_number")
            .agg(pl.col("avg_daily_consumption").mean().alias("prior"))
            .to_dict(as_series=False)
        )
        part_prior = dict(zip(part_prior["part_number"], part_prior["prior"]))
        location_prior = (
            sufficient.group_by("location")
            .agg(pl.col("avg_daily_consumption").mean().alias("prior"))
            .to_dict(as_series=False)
        )
        location_prior = dict(zip(location_prior["location"], location_prior["prior"]))

    for i in range(len(result)):
        row = result.row(i, named=True)
        if row["num_months"] >= 3:
            continue
        prior = None
        if row["part_number"] in part_prior and row["location"] in location_prior:
            prior = (part_prior[row["part_number"]] + location_prior[row["location"]]) / 2.0
        elif row["part_number"] in part_prior:
            prior = part_prior[row["part_number"]]
        elif row["location"] in location_prior:
            prior = location_prior[row["location"]]
        if prior is not None and prior > 0:
            n = row["num_months"]
            blend = (n * row["avg_daily_consumption"] + 1.0 * prior) / (n + 1.0) if n > 0 else prior
            result[i, result.columns.index("avg_daily_consumption")] = blend
            result[i, result.columns.index("used_borrow_strength")] = True

    # Fill nulls in CI columns
    result = result.with_columns([
        pl.col("avg_daily_consumption_lower_95ci").fill_null(pl.col("avg_daily_consumption")),
        pl.col("avg_daily_consumption_upper_95ci").fill_null(pl.col("avg_daily_consumption")),
        pl.col("consumption_std_error").fill_null(0.0),
    ])

    result = result.with_columns(
        pl.col("recent_avg_daily_consumption").fill_null(pl.col("avg_daily_consumption"))
    )

    # Select and sort final columns
    result = result.select([
        "part_number",
        "location",
        "total_quantity",
        "total_days",
        "avg_daily_consumption",
        "recent_avg_daily_consumption",
        "avg_daily_consumption_no_decay",
        "avg_daily_consumption_lower_95ci",
        "avg_daily_consumption_upper_95ci",
        "consumption_std_error",
        "num_months",
        "first_date",
        "last_date",
        "data_quality_score",
        "confidence_level",
        "has_sufficient_data",
        "used_borrow_strength",
        "consumption_trend",
        "trend_slope",
        "trend_confidence",
        "demand_shift",
    ]).sort(["part_number", "location"])
    
    LOGGER.info(
        "Calculated consumption for %d part-location combinations",
        len(result),
    )
    
    return result
