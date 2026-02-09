"""Pytest tests for consumption velocity dimension calculation.

Tests cover:
- Trend detection (increasing, decreasing, stable)
- Edge cases (insufficient data, multiple types, empty data)
- Integration with real data samples
"""

import pytest

import polars as pl

from src.dimensions.consumption_velocity import calculate_consumption_velocity


class TestConsumptionVelocityBasic:
    """Tests for basic consumption velocity calculation."""

    def test_increasing_trend(self):
        """Test detection of increasing consumption trend."""
        sales_df = pl.DataFrame({
            "PartNumber": ["PART1", "PART1", "PART1", "PART1", "PART1", "PART1"],
            "Location": ["LOC1", "LOC1", "LOC1", "LOC1", "LOC1", "LOC1"],
            "Date": ["2024-01-31", "2024-02-29", "2024-03-31", "2024-04-30", "2024-05-31", "2024-06-30"],
            "Quantity": [10, 12, 14, 16, 18, 20],  # Increasing trend
            "Type": ["Domestic", "Domestic", "Domestic", "Domestic", "Domestic", "Domestic"],
        })
        
        result = calculate_consumption_velocity(sales_df)
        
        assert len(result) == 1
        assert result["part_number"][0] == "PART1"
        assert result["location"][0] == "LOC1"
        assert result["consumption_trend"][0] == "increasing"
        assert result["avg_monthly_consumption"][0] > 0

    def test_decreasing_trend(self):
        """Test detection of decreasing consumption trend."""
        sales_df = pl.DataFrame({
            "PartNumber": ["PART1", "PART1", "PART1", "PART1", "PART1", "PART1"],
            "Location": ["LOC1", "LOC1", "LOC1", "LOC1", "LOC1", "LOC1"],
            "Date": ["2024-01-31", "2024-02-29", "2024-03-31", "2024-04-30", "2024-05-31", "2024-06-30"],
            "Quantity": [20, 18, 16, 14, 12, 10],  # Decreasing trend
            "Type": ["Domestic", "Domestic", "Domestic", "Domestic", "Domestic", "Domestic"],
        })
        
        result = calculate_consumption_velocity(sales_df)
        
        assert len(result) == 1
        assert result["consumption_trend"][0] == "decreasing"

    def test_stable_trend(self):
        """Test detection of stable consumption trend."""
        sales_df = pl.DataFrame({
            "PartNumber": ["PART1", "PART1", "PART1", "PART1", "PART1", "PART1"],
            "Location": ["LOC1", "LOC1", "LOC1", "LOC1", "LOC1", "LOC1"],
            "Date": ["2024-01-31", "2024-02-29", "2024-03-31", "2024-04-30", "2024-05-31", "2024-06-30"],
            "Quantity": [15, 15, 15, 15, 15, 15],  # Stable
            "Type": ["Domestic", "Domestic", "Domestic", "Domestic", "Domestic", "Domestic"],
        })
        
        result = calculate_consumption_velocity(sales_df)
        
        assert len(result) == 1
        assert result["consumption_trend"][0] in ["stable", "insufficient_data"]

    def test_insufficient_data(self):
        """Test handling of insufficient data."""
        sales_df = pl.DataFrame({
            "PartNumber": ["PART1"],
            "Location": ["LOC1"],
            "Date": ["2024-01-31"],
            "Quantity": [10],
            "Type": ["Domestic"],
        })
        
        result = calculate_consumption_velocity(sales_df)
        
        assert len(result) == 1
        assert result["consumption_trend"][0] == "insufficient_data"

    def test_empty_dataframe(self):
        """Test handling of empty DataFrame."""
        sales_df = pl.DataFrame({
            "PartNumber": [],
            "Location": [],
            "Date": [],
            "Quantity": [],
            "Type": [],
        })
        
        result = calculate_consumption_velocity(sales_df)
        
        assert len(result) == 0
        assert result.schema["part_number"] == pl.Utf8

    def test_multiple_types_aggregated(self):
        """Test that multiple types are aggregated correctly."""
        sales_df = pl.DataFrame({
            "PartNumber": ["PART1", "PART1", "PART1", "PART1"],
            "Location": ["LOC1", "LOC1", "LOC1", "LOC1"],
            "Date": ["2024-01-31", "2024-01-31", "2024-02-29", "2024-02-29"],
            "Quantity": [10, 5, 20, 10],  # Same month, different types
            "Type": ["Domestic", "International", "Domestic", "Kits"],
        })
        
        result = calculate_consumption_velocity(sales_df)
        
        assert len(result) == 1
        # Should aggregate by month: Jan = 15, Feb = 30
        assert result["num_months"][0] == 2
        assert result["avg_monthly_consumption"][0] == 22.5  # (15 + 30) / 2

    def test_negative_quantities_filtered(self):
        """Test that negative quantities are filtered out."""
        sales_df = pl.DataFrame({
            "PartNumber": ["PART1", "PART1", "PART1"],
            "Location": ["LOC1", "LOC1", "LOC1"],
            "Date": ["2024-01-31", "2024-02-29", "2024-03-31"],
            "Quantity": [10, -5, 20],  # Negative should be filtered
            "Type": ["Domestic", "Domestic", "Domestic"],
        })
        
        result = calculate_consumption_velocity(sales_df)
        
        assert len(result) == 1
        # Should only use positive quantities: Jan = 10, Mar = 20
        assert result["num_months"][0] == 2

    def test_zero_quantities_filtered(self):
        """Test that zero quantities are filtered out."""
        sales_df = pl.DataFrame({
            "PartNumber": ["PART1", "PART1", "PART1"],
            "Location": ["LOC1", "LOC1", "LOC1"],
            "Date": ["2024-01-31", "2024-02-29", "2024-03-31"],
            "Quantity": [10, 0, 20],  # Zero should be filtered
            "Type": ["Domestic", "Domestic", "Domestic"],
        })
        
        result = calculate_consumption_velocity(sales_df)
        
        assert len(result) == 1
        assert result["num_months"][0] == 2

    def test_multiple_parts_locations(self):
        """Test calculation for multiple parts and locations."""
        sales_df = pl.DataFrame({
            "PartNumber": ["PART1", "PART1", "PART2", "PART2"],
            "Location": ["LOC1", "LOC2", "LOC1", "LOC2"],
            "Date": ["2024-01-31", "2024-01-31", "2024-01-31", "2024-01-31"],
            "Quantity": [10, 20, 30, 40],
            "Type": ["Domestic", "Domestic", "Domestic", "Domestic"],
        })
        
        result = calculate_consumption_velocity(sales_df)
        
        assert len(result) == 4  # 2 parts × 2 locations
        assert set(result["part_number"].to_list()) == {"PART1", "PART2"}
        assert set(result["location"].to_list()) == {"LOC1", "LOC2"}

    def test_output_schema(self):
        """Test that output has correct schema."""
        sales_df = pl.DataFrame({
            "PartNumber": ["PART1", "PART1", "PART1", "PART1", "PART1", "PART1"],
            "Location": ["LOC1", "LOC1", "LOC1", "LOC1", "LOC1", "LOC1"],
            "Date": ["2024-01-31", "2024-02-29", "2024-03-31", "2024-04-30", "2024-05-31", "2024-06-30"],
            "Quantity": [10, 12, 14, 16, 18, 20],
            "Type": ["Domestic", "Domestic", "Domestic", "Domestic", "Domestic", "Domestic"],
        })
        
        result = calculate_consumption_velocity(sales_df)
        
        expected_columns = [
            "part_number",
            "location",
            "avg_monthly_consumption",
            "consumption_trend",
            "num_months",
            "first_date",
            "last_date",
            "recent_avg_consumption",
            "previous_avg_consumption",
            "trend_slope",
            "trend_confidence",
            "demand_shift",
        ]
        assert list(result.columns) == expected_columns
        assert result["part_number"].dtype == pl.Utf8
        assert result["location"].dtype == pl.Utf8
        assert result["avg_monthly_consumption"].dtype == pl.Float64
        assert result["consumption_trend"].dtype == pl.Utf8
        assert result["trend_slope"].dtype == pl.Float64
        assert result["trend_confidence"].dtype == pl.Utf8
        assert result["demand_shift"].dtype == pl.Boolean


@pytest.mark.integration
class TestConsumptionVelocityIntegration:
    """Integration tests with real data samples."""

    def test_with_real_data_files(self):
        """Test with real data structure (if files exist)."""
        try:
            from src.exploration import load_raw_data
            
            sales_df = load_raw_data("sales_history")
        except FileNotFoundError:
            pytest.skip("Raw data files not found, skipping integration test")
        
        if sales_df.is_empty():
            pytest.skip("Raw data files are empty, skipping integration test")
        
        result = calculate_consumption_velocity(sales_df)
        
        # Verify we got some results
        assert len(result) > 0
        
        # Verify schema
        expected_columns = [
            "part_number",
            "location",
            "avg_monthly_consumption",
            "consumption_trend",
            "num_months",
            "first_date",
            "last_date",
            "recent_avg_consumption",
            "previous_avg_consumption",
            "trend_slope",
            "trend_confidence",
            "demand_shift",
        ]
        assert list(result.columns) == expected_columns

        # Verify all consumption values are positive
        assert result["avg_monthly_consumption"].min() > 0
        
        # Verify trend values are valid
        valid_trends = {"increasing", "decreasing", "stable", "insufficient_data"}
        assert all(result["consumption_trend"].is_in(valid_trends))
        
        # Verify data types
        assert result["part_number"].dtype == pl.Utf8
        assert result["location"].dtype == pl.Utf8
        assert result["avg_monthly_consumption"].dtype == pl.Float64
        assert result["consumption_trend"].dtype == pl.Utf8
        assert result["num_months"].dtype == pl.Int64
