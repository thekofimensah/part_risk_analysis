"""Pytest tests for expected arrival coverage dimension calculation.

Tests cover:
- Expected arrival coverage calculation
- Edge cases (no arrivals, missing data)
- Integration with real data samples
- Prediction intervals and data quality metrics
"""

import pytest

import polars as pl

from src.dimensions.expected_arrival_coverage import calculate_expected_arrival_coverage


def create_consumption_df(
    part_numbers: list[str],
    locations: list[str],
    avg_daily_consumption: list[float],
    lower_ci: list[float] | None = None,
    upper_ci: list[float] | None = None,
    data_quality_score: list[float] | None = None,
    confidence_level: list[str] | None = None,
    has_sufficient_data: list[bool] | None = None,
) -> pl.DataFrame:
    """Helper to create consumption DataFrame with all sophisticated columns."""
    n = len(part_numbers)
    if lower_ci is None:
        lower_ci = [c * 0.9 for c in avg_daily_consumption]  # Default: 10% lower
    if upper_ci is None:
        upper_ci = [c * 1.1 for c in avg_daily_consumption]  # Default: 10% higher
    if data_quality_score is None:
        data_quality_score = [75.0] * n  # Default: good quality
    if confidence_level is None:
        confidence_level = ["high"] * n
    if has_sufficient_data is None:
        has_sufficient_data = [True] * n
    
    return pl.DataFrame({
        "part_number": part_numbers,
        "location": locations,
        "avg_daily_consumption": avg_daily_consumption,
        "avg_daily_consumption_lower_95ci": lower_ci,
        "avg_daily_consumption_upper_95ci": upper_ci,
        "consumption_std_error": [0.1] * n,
        "data_quality_score": data_quality_score,
        "confidence_level": confidence_level,
        "has_sufficient_data": has_sufficient_data,
    })


class TestExpectedArrivalCoverageBasic:
    """Tests for basic expected arrival coverage calculation."""

    def test_will_cover_demand(self):
        """Test when expected arrivals will cover demand."""
        time_to_stockout_df = pl.DataFrame({
            "part_number": ["PART1"],
            "location": ["LOC1"],
            "days_to_stockout": [30.0],
            "quantity_available": [100],
        })
        
        # Use a future date (45 days from now)
        from datetime import datetime, timedelta
        future_date = (datetime.now() + timedelta(days=45)).strftime("%Y-%m-%d")
        
        sales_backorders_df = pl.DataFrame({
            "PartNumber": ["PART1"],
            "Location": ["LOC1"],
            "PurchaseOrderDetails": [
                [
                    {
                        "PONumber": "PO1",
                        "Location": "LOC1",
                        "ExpectedArrivalDates": [
                            {"ExpectedArrivalDate": future_date, "ExpectedArrivalQty": "300"}
                        ],
                    }
                ]
            ],
        })
        
        consumption_df = create_consumption_df(
            ["PART1"], ["LOC1"], [5.0]  # 5 units per day
        )
        
        result = calculate_expected_arrival_coverage(
            time_to_stockout_df, sales_backorders_df, consumption_df
        )
        
        assert len(result) == 1
        days = int(result["days_until_arrival"][0])
        assert days >= 44, "arrival should be ~45 days ahead (avoids date flakiness)"
        # Arrival quantity: 300; consumption until arrival = days * 5
        # Coverage ratio: 300 / (days*5) > 1.0, so will cover
        assert result["will_cover_demand"][0] is True
        assert result["coverage_ratio"][0] >= 1.0
        # Prediction intervals: lower = days * upper_ci (worst case), upper = days * lower_ci (best case)
        assert result["consumption_until_arrival_lower_95ci"][0] == pytest.approx(days * 5.5, rel=1e-6)
        assert result["consumption_until_arrival_upper_95ci"][0] == pytest.approx(days * 4.5, rel=1e-6)
        # Quality columns will be defaults (0.0, "insufficient", False) since time_to_stockout_df doesn't have them
        # In real usage, these would come from time_to_stockout_df which has them from consumption dimension
        assert result["consumption_data_quality_score"][0] == 0.0  # Default when not in time_to_stockout_df
        assert result["consumption_confidence_level"][0] == "insufficient"  # Default when not in time_to_stockout_df
        assert result["has_sufficient_consumption_data"][0] is False  # Default when not in time_to_stockout_df

    def test_will_not_cover_demand(self):
        """Test when expected arrivals will not cover demand."""
        time_to_stockout_df = pl.DataFrame({
            "part_number": ["PART1"],
            "location": ["LOC1"],
            "days_to_stockout": [30.0],
            "quantity_available": [100],
        })
        
        # Use a future date (45 days from now)
        from datetime import datetime, timedelta
        future_date = (datetime.now() + timedelta(days=45)).strftime("%Y-%m-%d")
        
        sales_backorders_df = pl.DataFrame({
            "PartNumber": ["PART1"],
            "Location": ["LOC1"],
            "PurchaseOrderDetails": [
                [
                    {
                        "PONumber": "PO1",
                        "Location": "LOC1",
                        "ExpectedArrivalDates": [
                            {"ExpectedArrivalDate": future_date, "ExpectedArrivalQty": "50"}
                        ],
                    }
                ]
            ],
        })
        
        consumption_df = create_consumption_df(
            ["PART1"], ["LOC1"], [5.0]  # 5 units per day
        )
        
        result = calculate_expected_arrival_coverage(
            time_to_stockout_df, sales_backorders_df, consumption_df
        )
        
        assert len(result) == 1
        days = int(result["days_until_arrival"][0])
        assert days >= 44, "arrival should be ~45 days ahead"
        # Arrival quantity: 50; consumption until arrival = days * 5
        # Coverage ratio: 50 / (days*5) < 1.0, so will not cover
        assert result["will_cover_demand"][0] is False
        assert result["coverage_ratio"][0] < 1.0
        # Prediction intervals
        assert result["consumption_until_arrival_lower_95ci"][0] == pytest.approx(days * 5.5, rel=1e-6)
        assert result["consumption_until_arrival_upper_95ci"][0] == pytest.approx(days * 4.5, rel=1e-6)

    def test_no_expected_arrivals(self):
        """Test when there are no expected arrivals."""
        time_to_stockout_df = pl.DataFrame({
            "part_number": ["PART1"],
            "location": ["LOC1"],
            "days_to_stockout": [30.0],
            "quantity_available": [100],
        })
        
        sales_backorders_df = pl.DataFrame({
            "PartNumber": ["PART1"],
            "Location": ["LOC1"],
            "PurchaseOrderDetails": [[]],  # No POs
        })
        
        consumption_df = create_consumption_df(
            ["PART1"], ["LOC1"], [5.0]
        )
        
        result = calculate_expected_arrival_coverage(
            time_to_stockout_df, sales_backorders_df, consumption_df
        )
        
        assert len(result) == 1
        assert result["will_cover_demand"][0] is False
        assert result["arrival_quantity"][0] == 0
        assert result["consumption_until_arrival"][0] == 0.0

    def test_empty_dataframe(self):
        """Test handling of empty DataFrame."""
        time_to_stockout_df = pl.DataFrame({
            "part_number": [],
            "location": [],
            "days_to_stockout": [],
            "quantity_available": [],
        })
        
        sales_backorders_df = pl.DataFrame({
            "PartNumber": [],
            "Location": [],
            "PurchaseOrderDetails": [],
        })
        
        consumption_df = create_consumption_df(
            [], [], []
        )
        
        result = calculate_expected_arrival_coverage(
            time_to_stockout_df, sales_backorders_df, consumption_df
        )
        
        assert len(result) == 0
        assert result.schema["part_number"] == pl.Utf8

    def test_output_schema(self):
        """Test that output has correct schema."""
        time_to_stockout_df = pl.DataFrame({
            "part_number": ["PART1"],
            "location": ["LOC1"],
            "days_to_stockout": [30.0],
            "quantity_available": [100],
        })
        
        sales_backorders_df = pl.DataFrame({
            "PartNumber": ["PART1"],
            "Location": ["LOC1"],
            "PurchaseOrderDetails": [[]],
        })
        
        consumption_df = create_consumption_df(
            ["PART1"], ["LOC1"], [5.0]
        )
        
        result = calculate_expected_arrival_coverage(
            time_to_stockout_df, sales_backorders_df, consumption_df
        )
        
        expected_columns = [
            "part_number",
            "location",
            "will_cover_demand",
            "days_until_arrival",
            "arrival_quantity",
            "consumption_until_arrival",
            "consumption_until_arrival_lower_95ci",
            "consumption_until_arrival_upper_95ci",
            "coverage_ratio",
            "coverage_marginal",
            "consumption_data_quality_score",
            "consumption_confidence_level",
            "has_sufficient_consumption_data",
        ]
        assert list(result.columns) == expected_columns
        assert result["will_cover_demand"].dtype == pl.Boolean
        assert result["coverage_marginal"].dtype == pl.Boolean
        assert result["consumption_until_arrival_lower_95ci"].dtype == pl.Float64
        assert result["consumption_until_arrival_upper_95ci"].dtype == pl.Float64
        assert result["consumption_data_quality_score"].dtype == pl.Float64
        assert result["consumption_confidence_level"].dtype == pl.Utf8
        assert result["has_sufficient_consumption_data"].dtype == pl.Boolean


@pytest.mark.integration
class TestExpectedArrivalCoverageIntegration:
    """Integration tests with real data samples."""

    def test_with_real_data_files(self):
        """Test with real data structure (if files exist)."""
        try:
            from src.exploration import load_raw_data
            from src.dimensions.consumption import calculate_consumption_per_part_location
            from src.dimensions.time_to_stockout import calculate_time_to_stockout
            
            qoh_df = load_raw_data("qoh_history")
            sales_df = load_raw_data("sales_history")
            backorders_df = load_raw_data("sales_backorders")
        except FileNotFoundError:
            pytest.skip("Raw data files not found, skipping integration test")
        
        if qoh_df.is_empty() or sales_df.is_empty():
            pytest.skip("Raw data files are empty, skipping integration test")
        
        # Calculate dependencies
        consumption_df = calculate_consumption_per_part_location(sales_df)
        time_to_stockout_df = calculate_time_to_stockout(qoh_df, consumption_df)
        
        result = calculate_expected_arrival_coverage(
            time_to_stockout_df, backorders_df, consumption_df
        )
        
        # Verify we got some results
        assert len(result) > 0
        
        # Verify schema
        expected_columns = [
            "part_number",
            "location",
            "will_cover_demand",
            "days_until_arrival",
            "arrival_quantity",
            "consumption_until_arrival",
            "consumption_until_arrival_lower_95ci",
            "consumption_until_arrival_upper_95ci",
            "coverage_ratio",
            "coverage_marginal",
            "consumption_data_quality_score",
            "consumption_confidence_level",
            "has_sufficient_consumption_data",
        ]
        assert list(result.columns) == expected_columns
        
        # Verify coverage ratios are non-negative
        assert result["coverage_ratio"].min() >= 0
        
        # Verify prediction intervals are reasonable
        # Lower CI (worst case: higher consumption) should be >= expected
        # Upper CI (best case: lower consumption) should be <= expected
        valid_intervals = result.filter(
            (pl.col("consumption_until_arrival").is_not_null())
            & (pl.col("consumption_until_arrival") > 0)
            & (pl.col("consumption_until_arrival_lower_95ci").is_not_null())
            & (pl.col("consumption_until_arrival_upper_95ci").is_not_null())
        )
        if len(valid_intervals) > 0:
            # Lower CI (worst case) should be >= expected (higher consumption = more consumption until arrival)
            assert (valid_intervals["consumption_until_arrival_lower_95ci"] >= valid_intervals["consumption_until_arrival"]).all(), \
                "Lower CI (worst case) should be >= expected consumption"
            # Upper CI (best case) should be <= expected (lower consumption = less consumption until arrival)
            assert (valid_intervals["consumption_until_arrival_upper_95ci"] <= valid_intervals["consumption_until_arrival"]).all(), \
                "Upper CI (best case) should be <= expected consumption"