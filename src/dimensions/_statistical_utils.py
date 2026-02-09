"""Statistical utilities for dimension calculations.

Provides functions for handling sparse data, calculating confidence intervals,
weighted estimates with effective sample size, gap-aware quality scoring,
and other statistical operations needed for sophisticated dimension calculations.

Section 1 (Sparse Data) improvements:
- Weighted estimates with exponential decay and effective N in CIs.
- Gap-aware recency penalty in quality score.
- Adaptive minimum and low_precision confidence level.
"""

import logging
from typing import Any

import polars as pl

LOGGER = logging.getLogger(__name__)


def effective_sample_size(weights: pl.Series) -> float:
    """Compute effective sample size for weighted data.

    n_eff = (sum(w))^2 / sum(w^2). When weights are equal, n_eff = n.
    When weights are unequal (e.g. exponential decay), n_eff < n.

    Args:
        weights: Polars Series of non-negative weights.

    Returns:
        Effective sample size (float). Returns 0.0 if weights sum to 0 or empty.
    """
    if weights.is_empty() or weights.null_count() == len(weights):
        return 0.0
    w = weights.filter(weights.is_not_null() & (weights > 0))
    if len(w) == 0:
        return 0.0
    sum_w = w.sum()
    if sum_w is None or sum_w <= 0:
        return 0.0
    sum_w2 = (w * w).sum()
    if sum_w2 is None or sum_w2 <= 0:
        return float(len(w))
    return (sum_w * sum_w) / sum_w2


def weighted_mean_confidence_interval(
    values: pl.Series,
    weights: pl.Series,
    confidence_level: float = 0.95,
    use_effective_n: bool = True,
) -> tuple[float | None, float | None, float | None, float | None]:
    """Weighted mean and confidence interval using effective sample size.

    Weighted mean = sum(w_i * x_i) / sum(w_i).
    Weighted variance = sum(w_i * (x_i - mean)^2) / sum(w_i).
    SE = sqrt(variance / n_eff) where n_eff = (sum w)^2 / sum(w^2).

    Args:
        values: Polars Series of numeric values.
        weights: Polars Series of weights (same length as values).
        confidence_level: Confidence level (default 0.95).
        use_effective_n: If True, use effective sample size in SE; else use len.

    Returns:
        Tuple of (mean, lower_bound, upper_bound, std_error).
        Returns (None, None, None, None) if insufficient data.
    """
    if values.is_empty() or weights.is_empty():
        return None, None, None, None
    if len(values) != len(weights):
        LOGGER.warning("values and weights length mismatch in weighted_mean_confidence_interval")
        return None, None, None, None

    mask = values.is_not_null() & weights.is_not_null() & (weights > 0)
    v = values.filter(mask)
    w = weights.filter(mask)
    if len(v) < 2:
        return None, None, None, None

    sum_w = w.sum()
    if sum_w is None or sum_w <= 0:
        return None, None, None, None
    mean_val = (v * w).sum() / sum_w
    if mean_val is None:
        return None, None, None, None

    # Weighted variance (population formula with weights)
    sq_diff = (v - mean_val) * (v - mean_val)
    weighted_var = (w * sq_diff).sum() / sum_w
    if weighted_var is None or weighted_var < 0:
        weighted_var = 0.0

    n_eff = effective_sample_size(w) if use_effective_n else float(len(v))
    if n_eff < 2:
        n_eff = 2.0
    import math
    std_error = math.sqrt(weighted_var / n_eff) if weighted_var > 0 else 0.0

    z_scores = {0.90: 1.645, 0.95: 1.96, 0.99: 2.576}
    z = z_scores.get(confidence_level, 1.96)
    lower = mean_val - z * std_error
    upper = mean_val + z * std_error

    return mean_val, lower, upper, std_error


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
    days_gap_between_last_two: int | None = None,
) -> float:
    """Calculate data quality score (0-100) based on data density and recency.

    Components:
    - Data Density Score (0-50 points): Percentage of time period with data
    - Sample Size Score (0-30 points): Number of months with data (capped at 12 months)
    - Recency Score (0-20 points): How recent the last data point is
    - Gap penalty (Section 1): Penalise long gaps between last two observations
      (stale or intermittent demand). Subtracts up to 15 points for large gaps.

    Args:
        num_months_with_data: Number of months with actual data.
        total_months_span: Total months in the time period.
        days_since_last_data: Days since last data point (optional).
        days_gap_between_last_two: Days between last and second-to-last observation
            (optional). Large gaps indicate intermittent/stale demand and reduce score.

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

    # Gap-aware recency (Section 1): penalise long gap between last two observations
    gap_penalty = 0.0
    if days_gap_between_last_two is not None and num_months_with_data >= 2:
        # Gap > 90 days: subtract up to 15 points; linear scale 0-90 days = 0 penalty, 90-365 = 15
        if days_gap_between_last_two > 365:
            gap_penalty = 15.0
        elif days_gap_between_last_two > 90:
            gap_penalty = 15.0 * (days_gap_between_last_two - 90) / (365 - 90)

    total_score = density_score + sample_score + recency_score - gap_penalty

    return min(100.0, max(0.0, total_score))


def get_confidence_level(num_months: int, min_months: int = 3) -> str:
    """Get confidence level based on sample size.

    Args:
        num_months: Number of months with data.
        min_months: Minimum months required for any confidence.

    Returns:
        Confidence level: "high" (≥12), "medium" (6-11), "low" (3-5),
        "low_precision" (1 to min_months-1 when using borrow strength),
        "insufficient" (0 months).
    """
    if num_months < 1:
        return "insufficient"
    if num_months < min_months:
        return "low_precision"  # Caller may use borrow strength and still show estimate
    elif num_months >= 12:
        return "high"
    elif num_months >= 6:
        return "medium"
    else:
        return "low"


def get_confidence_level_adaptive(
    num_months: int,
    min_months: int = 3,
    global_sparse: bool = False,
) -> str:
    """Get confidence level with adaptive minimum (Section 1).

    When global data is sparse, we still show an estimate for 1-2 months
    but flag as low_precision instead of insufficient.

    Args:
        num_months: Number of months with data.
        min_months: Minimum months for "low" or above.
        global_sparse: If True, treat 1 to min_months-1 as low_precision
            (still show estimate); if False, same as get_confidence_level.

    Returns:
        Confidence level string.
    """
    if num_months < 1:
        return "insufficient"
    if num_months < min_months:
        return "low_precision"  # Estimate shown (with or without borrow strength)
    elif num_months >= 12:
        return "high"
    elif num_months >= 6:
        return "medium"
    else:
        return "low"


def exponential_decay_weights(
    num_observations: int,
    half_life_months: float = 6.0,
    most_recent_first: bool = True,
) -> list[float]:
    """Weights for recency-weighted estimates (Section 1).

    Weight for position i (0 = most recent if most_recent_first): decay^i
    where decay = 0.5^(1/half_life_months) so that weight halves every half_life_months.

    Args:
        num_observations: Number of observations (e.g. months).
        half_life_months: Months after which weight halves (default 6).
        most_recent_first: If True, index 0 is most recent (default).

    Returns:
        List of weights, same length as num_observations.
    """
    if num_observations <= 0:
        return []
    import math
    decay = math.pow(0.5, 1.0 / half_life_months)
    if most_recent_first:
        # w[0] = 1, w[1] = decay, w[2] = decay^2, ...
        weights = [math.pow(decay, i) for i in range(num_observations)]
    else:
        # oldest first: w[-1] = 1 (most recent), w[-2] = decay, ...
        weights = [math.pow(decay, num_observations - 1 - i) for i in range(num_observations)]
    return weights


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
