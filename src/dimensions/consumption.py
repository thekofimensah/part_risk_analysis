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
    calculate_confidence_interval,
    calculate_data_quality_score,
    calculate_exponential_smoothing,
    get_confidence_level,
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
            - confidence_level: Confidence level ("high", "medium", "low", "insufficient")
            - has_sufficient_data: Boolean indicating if sufficient data exists (≥3 months)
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
                "avg_daily_consumption_lower_95ci": pl.Float64,
                "avg_daily_consumption_upper_95ci": pl.Float64,
                "consumption_std_error": pl.Float64,
                "num_months": pl.Int64,
                "first_date": pl.Utf8,
                "last_date": pl.Utf8,
                "data_quality_score": pl.Float64,
                "confidence_level": pl.Utf8,
                "has_sufficient_data": pl.Boolean,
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
    
    # Then aggregate by PartNumber and Location across all months
    # Calculate total quantity and date range, including monthly quantities for CI calculation
    basic_stats = (
        monthly_agg.group_by(["PartNumber", "Location"])
        .agg(
            [
                pl.sum("monthly_quantity").alias("total_quantity"),
                pl.count("Date").alias("num_months"),
                pl.min("Date").alias("first_date"),
                pl.max("Date").alias("last_date"),
                # Keep monthly quantities for confidence interval calculation
                pl.col("monthly_quantity").alias("monthly_quantities"),
            ]
        )
    )
    
    # Calculate confidence intervals and data quality metrics per part-location
    result_rows = []
    for row in basic_stats.iter_rows(named=True):
        part_number = row["PartNumber"]
        location = row["Location"]
        total_quantity = row["total_quantity"]
        num_months = row["num_months"]
        first_date = row["first_date"]
        last_date = row["last_date"]
        monthly_quantities = row["monthly_quantities"]
        
        # Calculate total days from first_date to today
        first_date_obj = datetime.strptime(first_date, "%Y-%m-%d").date()
        total_days = (datetime.now().date() - first_date_obj).days + 1
        
        # Calculate average daily consumption
        avg_daily_consumption = total_quantity / total_days if total_days > 0 else 0.0
        
        # Calculate confidence interval for daily consumption
        # Convert monthly quantities to daily rates for CI calculation
        # monthly_quantities is a Polars Series from the aggregation
        monthly_list = []
        if monthly_quantities is not None:
            # Convert to list if it's a Series
            if hasattr(monthly_quantities, 'to_list'):
                monthly_list = monthly_quantities.to_list()
            elif isinstance(monthly_quantities, list):
                monthly_list = monthly_quantities
            elif hasattr(monthly_quantities, '__iter__'):
                monthly_list = list(monthly_quantities)
        
        if len(monthly_list) >= 2:
            # Calculate daily consumption per month (approximate: monthly_qty / days_in_month)
            # Then scale to match the overall avg_daily_consumption calculation
            daily_consumptions = []
            for monthly_qty in monthly_list:
                if monthly_qty is not None:
                    try:
                        # Approximate: assume 30.44 days per month on average
                        daily_consumptions.append(float(monthly_qty) / 30.44)
                    except (ValueError, TypeError):
                        pass
            
            if len(daily_consumptions) >= 2:
                daily_series = pl.Series("daily", daily_consumptions)
                mean_val, lower_ci_raw, upper_ci_raw = calculate_confidence_interval(daily_series, 0.95)
                
                # The CI is calculated from monthly variations, but we need to scale it
                # to match the overall calculation (total_quantity / total_days)
                # The mean from monthly data should be close to avg_daily_consumption
                # Adjust CI to be relative to the overall average
                if mean_val is not None and mean_val > 0:
                    # Scale factor: how much the overall average differs from monthly mean
                    scale_factor = avg_daily_consumption / mean_val if mean_val > 0 else 1.0
                    lower_ci = lower_ci_raw * scale_factor if lower_ci_raw is not None else avg_daily_consumption
                    upper_ci = upper_ci_raw * scale_factor if upper_ci_raw is not None else avg_daily_consumption
                else:
                    lower_ci = avg_daily_consumption
                    upper_ci = avg_daily_consumption
                
                # Calculate standard error (scaled)
                std_dev = pl.Series(daily_consumptions).std()
                if std_dev is not None and mean_val is not None and mean_val > 0:
                    scale_factor = avg_daily_consumption / mean_val
                    std_error = (std_dev / (len(daily_consumptions) ** 0.5)) * scale_factor
                else:
                    std_error = None
            else:
                mean_val = avg_daily_consumption
                lower_ci = avg_daily_consumption
                upper_ci = avg_daily_consumption
                std_error = None
        else:
            mean_val = avg_daily_consumption
            lower_ci = avg_daily_consumption
            upper_ci = avg_daily_consumption
            std_error = None
        
        # Calculate data quality score
        # Estimate total months span (from first_date to today)
        total_months_span = total_days / 30.44
        
        # Calculate days since last data
        last_date_obj = datetime.strptime(last_date, "%Y-%m-%d").date()
        days_since_last = (datetime.now().date() - last_date_obj).days
        
        data_quality = calculate_data_quality_score(
            num_months_with_data=num_months,
            total_months_span=total_months_span,
            days_since_last_data=days_since_last,
        )
        
        # Get confidence level
        confidence_level = get_confidence_level(num_months, min_months=3)
        has_sufficient_data = num_months >= 3
        
        result_rows.append({
            "part_number": part_number,
            "location": location,
            "total_quantity": total_quantity,
            "total_days": total_days,
            "avg_daily_consumption": avg_daily_consumption,
            "avg_daily_consumption_lower_95ci": lower_ci,
            "avg_daily_consumption_upper_95ci": upper_ci,
            "consumption_std_error": std_error,
            "num_months": num_months,
            "first_date": first_date,
            "last_date": last_date,
            "data_quality_score": data_quality,
            "confidence_level": confidence_level,
            "has_sufficient_data": has_sufficient_data,
        })
    
    result = pl.DataFrame(result_rows)
    
    # Fill nulls in CI columns
    result = result.with_columns([
        pl.col("avg_daily_consumption_lower_95ci").fill_null(pl.col("avg_daily_consumption")),
        pl.col("avg_daily_consumption_upper_95ci").fill_null(pl.col("avg_daily_consumption")),
        pl.col("consumption_std_error").fill_null(0.0),
    ])
    
    # Select and sort final columns
    result = result.select([
        "part_number",
        "location",
        "total_quantity",
        "total_days",
        "avg_daily_consumption",
        "avg_daily_consumption_lower_95ci",
        "avg_daily_consumption_upper_95ci",
        "consumption_std_error",
        "num_months",
        "first_date",
        "last_date",
        "data_quality_score",
        "confidence_level",
        "has_sufficient_data",
    ]).sort(["part_number", "location"])
    
    LOGGER.info(
        "Calculated consumption for %d part-location combinations",
        len(result),
    )
    
    return result
