"""Statistical utilities for dimension calculations.

Provides functions for handling sparse data and dimension calculations:

- effective_sample_size: Effective N for weighted data (sum w)^2 / sum(w^2).
- weighted_mean_confidence_interval: Weighted mean and 95% CI using weights and effective N.
- calculate_data_quality_score: 0-100 score from data density, sample size, recency, and
  optional gap penalty (long gap between last two observations reduces score).
- get_confidence_level: Maps num_months to "high" / "medium" / "low" / "low_precision" / "insufficient".
- exponential_decay_weights: Recency weights (e.g. half-life 6 months) for time-weighted estimates.

Used by consumption and other dimensions for sparse-data-aware estimates and CIs.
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
    - Gap penalty: Penalise long gaps between last two observations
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

    # Gap-aware recency: penalise long gap between last two observations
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


def exponential_decay_weights(
    num_observations: int,
    half_life_months: float = 6.0,
    most_recent_first: bool = True,
) -> list[float]:
    """Weights for recency-weighted estimates.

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


