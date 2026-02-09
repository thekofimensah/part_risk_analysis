"""Tests for statistical utilities (Section 1 sparse data)."""

import pytest

import polars as pl

from src.dimensions._statistical_utils import (
    calculate_data_quality_score,
    effective_sample_size,
    exponential_decay_weights,
    get_confidence_level,
    get_confidence_level_adaptive,
    weighted_mean_confidence_interval,
)


class TestEffectiveSampleSize:
    """Tests for effective_sample_size."""

    def test_equal_weights(self):
        w = pl.Series("w", [1.0, 1.0, 1.0])
        assert effective_sample_size(w) == pytest.approx(3.0)

    def test_unequal_weights(self):
        w = pl.Series("w", [1.0, 2.0, 3.0])
        n_eff = effective_sample_size(w)
        assert 2.0 < n_eff < 3.0

    def test_empty(self):
        assert effective_sample_size(pl.Series("w", [])) == 0.0

    def test_single_weight(self):
        assert effective_sample_size(pl.Series("w", [1.0])) == pytest.approx(1.0)


class TestWeightedMeanConfidenceInterval:
    """Tests for weighted_mean_confidence_interval."""

    def test_basic(self):
        v = pl.Series("v", [1.0, 2.0, 3.0])
        w = pl.Series("w", [1.0, 1.0, 1.0])
        mean, lower, upper, se = weighted_mean_confidence_interval(v, w, 0.95, use_effective_n=True)
        assert mean == pytest.approx(2.0)
        assert lower < mean < upper
        assert se is not None and se >= 0

    def test_insufficient_data(self):
        v = pl.Series("v", [1.0])
        w = pl.Series("w", [1.0])
        out = weighted_mean_confidence_interval(v, w)
        assert out[0] is None and out[1] is None


class TestExponentialDecayWeights:
    """Tests for exponential_decay_weights."""

    def test_length(self):
        w = exponential_decay_weights(5, half_life_months=6.0, most_recent_first=True)
        assert len(w) == 5
        assert w[0] == pytest.approx(1.0)
        assert w[1] < w[0]

    def test_most_recent_first(self):
        w = exponential_decay_weights(3, half_life_months=6.0, most_recent_first=True)
        assert w[0] >= w[1] >= w[2]


class TestDataQualityScoreGapPenalty:
    """Tests for gap-aware data quality score (Section 1)."""

    def test_no_gap(self):
        s = calculate_data_quality_score(4, 12, 10, None)
        assert 0 <= s <= 100

    def test_large_gap_penalises(self):
        s_no_gap = calculate_data_quality_score(4, 12, 10, None)
        s_large_gap = calculate_data_quality_score(4, 12, 10, 200)
        assert s_large_gap < s_no_gap


class TestGetConfidenceLevel:
    """Tests for get_confidence_level (Section 1: low_precision)."""

    def test_insufficient_zero(self):
        assert get_confidence_level(0) == "insufficient"

    def test_low_precision_one_two_months(self):
        assert get_confidence_level(1) == "low_precision"
        assert get_confidence_level(2) == "low_precision"

    def test_low_three_to_five(self):
        assert get_confidence_level(3) == "low"
        assert get_confidence_level(5) == "low"

    def test_medium_high(self):
        assert get_confidence_level(6) == "medium"
        assert get_confidence_level(12) == "high"


class TestGetConfidenceLevelAdaptive:
    """Tests for get_confidence_level_adaptive."""

    def test_same_as_get_confidence_level_when_not_sparse(self):
        assert get_confidence_level_adaptive(2, global_sparse=False) == "low_precision"
        assert get_confidence_level_adaptive(3) == "low"
