"""Statistical utilities for dimension calculations.

Provides functions for handling sparse data, calculating confidence intervals,
and other statistical operations needed for sophisticated dimension calculations.
"""

import logging
from typing import Any

import polars as pl

LOGGER = logging.getLogger(__name__)


def calculate_confidence_interval(
    values: pl.Series, confidence_level: float = 0.95
) -> tuple[float | None, float | None, float | None]:
    """Calculate confidence interval for a series of values.
    
    Uses standard error method: CI = mean ± z * SE, where SE = std / sqrt(n)
    
    Args:
        values: Polars Series of numeric values.
        confidence_level: Confidence level (default 0.95 for 95% CI).
        
    Returns:
        Tuple of (mean, lower_bound, upper_bound). Returns (None, None, None) if insufficient data.
    """
    if values.is_empty() or values.null_count() == len(values):
        return None, None, None
    
    # Filter out nulls
    non_null = values.filter(values.is_not_null())
    if len(non_null) < 2:
        return None, None, None
    
    mean_val = non_null.mean()
    std_val = non_null.std()
    n = len(non_null)
    
    if std_val is None or mean_val is None or n < 2:
        return None, None, None
    
    # Z-score for confidence level (approximate for 95% = 1.96)
    z_scores = {0.90: 1.645, 0.95: 1.96, 0.99: 2.576}
    z = z_scores.get(confidence_level, 1.96)
    
    # Standard error
    se = std_val / (n ** 0.5)
    
    lower = mean_val - z * se
    upper = mean_val + z * se
    
    return mean_val, lower, upper


def calculate_data_quality_score(
    num_months_with_data: int,
    total_months_span: int,
    days_since_last_data: int | None = None,
) -> float:
    """Calculate data quality score (0-100) based on data density and recency.
    
    Components:
    - Data Density Score (0-50 points): Percentage of time period with data
    - Sample Size Score (0-30 points): Number of months with data (capped at 12 months)
    - Recency Score (0-20 points): How recent the last data point is
    
    Args:
        num_months_with_data: Number of months with actual data.
        total_months_span: Total months in the time period.
        days_since_last_data: Days since last data point (optional).
        
    Returns:
        Data quality score (0-100, higher = better quality).
    """
    if total_months_span <= 0:
        return 0.0
    
    # Data Density Score (0-50 points)
    density_pct = min(num_months_with_data / total_months_span, 1.0)
    density_score = density_pct * 50
    
    # Sample Size Score (0-30 points)
    # 12 months = full score, scales linearly
    sample_score = min(num_months_with_data / 12.0, 1.0) * 30
    
    # Recency Score (0-20 points)
    if days_since_last_data is not None:
        # Recent data (within 30 days) = full score
        # Older data = decreasing score
        recency_pct = max(0.0, 1.0 - (days_since_last_data / 365.0))
        recency_score = recency_pct * 20
    else:
        # If recency unknown, assume recent (full score)
        recency_score = 20.0
    
    total_score = density_score + sample_score + recency_score
    
    return min(100.0, max(0.0, total_score))


def get_confidence_level(num_months: int, min_months: int = 3) -> str:
    """Get confidence level based on sample size.
    
    Args:
        num_months: Number of months with data.
        min_months: Minimum months required for any confidence.
        
    Returns:
        Confidence level: "high" (≥12), "medium" (6-11), "low" (3-5), "insufficient" (<3).
    """
    if num_months < min_months:
        return "insufficient"
    elif num_months >= 12:
        return "high"
    elif num_months >= 6:
        return "medium"
    else:
        return "low"


def calculate_exponential_smoothing(
    values: pl.Series, alpha: float = 0.3
) -> float | None:
    """Calculate exponentially weighted moving average.
    
    Gives more weight to recent values. Formula: EWMA = α * recent + (1-α) * historical
    
    Args:
        values: Polars Series of numeric values (should be sorted chronologically).
        alpha: Smoothing factor (0-1, higher = more weight to recent). Default 0.3.
        
    Returns:
        Exponentially smoothed average, or None if insufficient data.
    """
    if values.is_empty() or values.null_count() == len(values):
        return None
    
    non_null = values.filter(values.is_not_null()).to_list()
    if len(non_null) < 2:
        return None
    
    # Reverse to process from oldest to newest
    non_null = list(reversed(non_null))
    
    # Initialize with first value
    smoothed = non_null[0]
    
    # Apply exponential smoothing
    for value in non_null[1:]:
        smoothed = alpha * value + (1 - alpha) * smoothed
    
    return smoothed


def detect_outliers_iqr(values: pl.Series, factor: float = 1.5) -> pl.Series:
    """Detect outliers using Interquartile Range (IQR) method.
    
    Args:
        values: Polars Series of numeric values.
        factor: IQR factor (default 1.5, standard for moderate outliers).
        
    Returns:
        Boolean Series indicating outliers (True = outlier).
    """
    if values.is_empty() or values.null_count() == len(values):
        return pl.Series([False] * len(values))
    
    non_null = values.filter(values.is_not_null())
    if len(non_null) < 4:  # Need at least 4 values for quartiles
        return pl.Series([False] * len(values))
    
    q1 = non_null.quantile(0.25)
    q3 = non_null.quantile(0.75)
    iqr = q3 - q1
    
    if iqr is None or iqr == 0:
        return pl.Series([False] * len(values))
    
    lower_bound = q1 - factor * iqr
    upper_bound = q3 + factor * iqr
    
    return (values < lower_bound) | (values > upper_bound)


def cap_outliers(values: pl.Series, percentile: float = 0.95) -> pl.Series:
    """Cap outliers at specified percentile.
    
    Args:
        values: Polars Series of numeric values.
        percentile: Percentile to cap at (default 0.95 = 95th percentile).
        
    Returns:
        Series with outliers capped.
    """
    if values.is_empty() or values.null_count() == len(values):
        return values
    
    non_null = values.filter(values.is_not_null())
    if len(non_null) == 0:
        return values
    
    cap_value = non_null.quantile(percentile)
    if cap_value is None:
        return values
    
    return pl.when(values > cap_value).then(cap_value).otherwise(values)
