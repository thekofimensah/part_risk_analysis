"""Consumption dimension: calculates average daily consumption per part per location.

This module provides functions to calculate consumption metrics from sales_history data.
The main function aggregates monthly consumption data to produce average daily consumption
rates per part number per location.

The calculation uses the full period from the earliest date (first_date) to today,
not just the sum of days in months with data. This provides a true average daily rate.

Example:
    >>> from src.dimensions.consumption import calculate_consumption_per_part_location
    >>> import polars as pl
    >>> 
    >>> df = pl.DataFrame({
    ...     "Date": ["2023-01-31", "2023-02-28"],
    ...     "PartNumber": ["PART1", "PART1"],
    ...     "Location": ["LOC1", "LOC1"],
    ...     "Quantity": [31, 28],
    ...     "Type": ["Domestic", "Domestic"],
    ... })
    >>> result = calculate_consumption_per_part_location(df)
    >>> # avg_daily_consumption = total_quantity / days_from_first_date_to_today
    >>> # Example: 59 / days_from_2023-01-31_to_today
"""

import logging
from datetime import datetime
from typing import Any

import polars as pl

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
            - num_months: Number of months with consumption data
            - first_date: First date with consumption
            - last_date: Last date with consumption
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
                "num_months": pl.Int64,
                "first_date": pl.Utf8,
                "last_date": pl.Utf8,
            }
        )
    
    # Filter out negative quantities (returns/adjustments) and zero quantities
    # We only want actual consumption
    df = sales_history_df.filter(pl.col("Quantity") > 0)
    
    if df.is_empty():
        LOGGER.warning("No positive consumption quantities found")
        return pl.DataFrame(
            schema={
                "part_number": pl.Utf8,
                "location": pl.Utf8,
                "total_quantity": pl.Int64,
                "total_days": pl.Int64,
                "avg_daily_consumption": pl.Float64,
                "num_months": pl.Int64,
                "first_date": pl.Utf8,
                "last_date": pl.Utf8,
            }
        )
    
    # First, aggregate by PartNumber, Location, and Date to sum quantities across types
    # This ensures we don't double-count quantities when multiple types exist in same month
    monthly_agg = (
        df.group_by(["PartNumber", "Location", "Date"])
        .agg(
            [
                pl.sum("Quantity").alias("monthly_quantity"),
            ]
        )
    )
    
    # Then aggregate by PartNumber and Location across all months
    # Calculate total quantity and date range
    result = (
        monthly_agg.group_by(["PartNumber", "Location"])
        .agg(
            [
                pl.sum("monthly_quantity").alias("total_quantity"),
                pl.count("Date").alias("num_months"),
                pl.min("Date").alias("first_date"),
                pl.max("Date").alias("last_date"),
            ]
        )
        .with_columns(
            [
                # Calculate total days from first_date to today (inclusive)
                # This gives us the full period, not just months with data
                pl.col("first_date")
                .map_elements(
                    lambda date_str: (
                        datetime.now().date()
                        - datetime.strptime(date_str, "%Y-%m-%d").date()
                    ).days
                    + 1,  # +1 to include both start and end dates
                    return_dtype=pl.Int64,
                )
                .alias("total_days"),
                pl.col("PartNumber").alias("part_number"),
                pl.col("Location").alias("location"),
            ]
        )
        .with_columns(
            [
                # Calculate average daily consumption: total_quantity / total_days_from_first_to_today
                (pl.col("total_quantity") / pl.col("total_days")).alias(
                    "avg_daily_consumption"
                ),
            ]
        )
        .select(
            [
                "part_number",
                "location",
                "total_quantity",
                "total_days",
                "avg_daily_consumption",
                "num_months",
                "first_date",
                "last_date",
            ]
        )
        .sort(["part_number", "location"])
    )
    
    LOGGER.info(
        "Calculated consumption for %d part-location combinations",
        len(result),
    )
    
    return result
