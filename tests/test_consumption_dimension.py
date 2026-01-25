"""Pytest tests for consumption dimension calculation.

Tests cover:
- Days in month calculation (including leap years)
- Consumption calculation with various scenarios
- Edge cases (empty data, zero/negative quantities)
- Integration with real data samples

Note: The consumption calculation uses absolute days from first_date to today,
not just the sum of days in months with data.
"""

import pytest

import polars as pl

from src.dimensions.consumption import (
    calculate_consumption_per_part_location,
    calculate_days_in_month,
)


class TestDaysInMonth:
    """Tests for calculate_days_in_month function."""

    def test_regular_months(self):
        """Test calculation for regular months."""
        assert calculate_days_in_month("2023-01-31") == 31
        assert calculate_days_in_month("2023-03-31") == 31
        assert calculate_days_in_month("2023-04-30") == 30
        assert calculate_days_in_month("2023-05-31") == 31

    def test_february_non_leap_year(self):
        """Test February in non-leap year."""
        assert calculate_days_in_month("2023-02-28") == 28

    def test_february_leap_year(self):
        """Test February in leap year."""
        assert calculate_days_in_month("2024-02-29") == 29
        assert calculate_days_in_month("2020-02-29") == 29

    def test_invalid_date_handling(self):
        """Test that invalid dates are handled correctly."""
        # Feb 29 in non-leap year - function calculates actual days in month (28)
        result = calculate_days_in_month("2023-02-29")
        # The function calculates the actual days in Feb 2023, which is 28
        assert result == 28

    def test_edge_cases(self):
        """Test edge cases."""
        assert calculate_days_in_month("2023-12-31") == 31
        assert calculate_days_in_month("2023-06-30") == 30


class TestConsumptionCalculation:
    """Tests for calculate_consumption_per_part_location function."""

    def test_empty_dataframe(self):
        """Test with empty DataFrame."""
        df = pl.DataFrame(
            schema={
                "Date": pl.Utf8,
                "PartNumber": pl.Utf8,
                "Location": pl.Utf8,
                "Quantity": pl.Int64,
                "Type": pl.Utf8,
            }
        )
        result = calculate_consumption_per_part_location(df)
        
        assert isinstance(result, pl.DataFrame)
        assert len(result) == 0
        assert "part_number" in result.columns
        assert "location" in result.columns
        assert "avg_daily_consumption" in result.columns

    def test_no_positive_quantities(self):
        """Test with only zero and negative quantities."""
        df = pl.DataFrame({
            "Date": ["2023-01-31", "2023-02-28"],
            "PartNumber": ["PART1", "PART1"],
            "Location": ["LOC1", "LOC1"],
            "Quantity": [0, -5],
            "Type": ["Domestic", "Domestic"],
        })
        result = calculate_consumption_per_part_location(df)
        
        assert isinstance(result, pl.DataFrame)
        assert len(result) == 0

    def test_single_part_location_single_month(self):
        """Test with single part, location, and month."""
        from datetime import datetime
        
        df = pl.DataFrame({
            "Date": ["2023-01-31"],
            "PartNumber": ["PART1"],
            "Location": ["LOC1"],
            "Quantity": [31],  # 31 units in January
            "Type": ["Domestic"],
        })
        result = calculate_consumption_per_part_location(df)
        
        assert len(result) == 1
        row = result.to_dicts()[0]
        assert row["part_number"] == "PART1"
        assert row["location"] == "LOC1"
        assert row["total_quantity"] == 31
        # total_days should be from 2023-01-31 to today
        first_date = datetime.strptime("2023-01-31", "%Y-%m-%d").date()
        today = datetime.now().date()
        expected_days = (today - first_date).days + 1
        assert row["total_days"] == expected_days
        assert row["avg_daily_consumption"] == pytest.approx(31 / expected_days, rel=1e-6)
        assert row["num_months"] == 1

    def test_single_part_location_multiple_months(self):
        """Test with single part/location across multiple months."""
        from datetime import datetime
        
        df = pl.DataFrame({
            "Date": ["2023-01-31", "2023-02-28", "2023-03-31"],
            "PartNumber": ["PART1", "PART1", "PART1"],
            "Location": ["LOC1", "LOC1", "LOC1"],
            "Quantity": [31, 28, 62],  # 31 in Jan, 28 in Feb, 62 in Mar
            "Type": ["Domestic", "Domestic", "Domestic"],
        })
        result = calculate_consumption_per_part_location(df)
        
        assert len(result) == 1
        row = result.to_dicts()[0]
        assert row["part_number"] == "PART1"
        assert row["location"] == "LOC1"
        assert row["total_quantity"] == 121  # 31 + 28 + 62
        # total_days should be from earliest date (2023-01-31) to today
        first_date = datetime.strptime("2023-01-31", "%Y-%m-%d").date()
        today = datetime.now().date()
        expected_days = (today - first_date).days + 1
        assert row["total_days"] == expected_days
        assert row["avg_daily_consumption"] == pytest.approx(121 / expected_days, rel=1e-6)
        assert row["num_months"] == 3

    def test_multiple_types_same_month(self):
        """Test that multiple types in same month are aggregated correctly."""
        from datetime import datetime
        
        df = pl.DataFrame({
            "Date": ["2023-01-31", "2023-01-31", "2023-02-28"],
            "PartNumber": ["PART1", "PART1", "PART1"],
            "Location": ["LOC1", "LOC1", "LOC1"],
            "Quantity": [10, 15, 28],  # 10 + 15 = 25 in Jan, 28 in Feb
            "Type": ["Domestic", "International", "Domestic"],
        })
        result = calculate_consumption_per_part_location(df)
        
        assert len(result) == 1
        row = result.to_dicts()[0]
        assert row["total_quantity"] == 53  # 25 + 28
        # total_days should be from earliest date (2023-01-31) to today
        first_date = datetime.strptime("2023-01-31", "%Y-%m-%d").date()
        today = datetime.now().date()
        expected_days = (today - first_date).days + 1
        assert row["total_days"] == expected_days
        assert row["avg_daily_consumption"] == pytest.approx(53 / expected_days, rel=1e-6)
        assert row["num_months"] == 2  # Only 2 unique months

    def test_multiple_parts_locations(self):
        """Test with multiple parts and locations."""
        df = pl.DataFrame({
            "Date": ["2023-01-31", "2023-01-31", "2023-02-28"],
            "PartNumber": ["PART1", "PART2", "PART1"],
            "Location": ["LOC1", "LOC1", "LOC2"],
            "Quantity": [31, 31, 28],
            "Type": ["Domestic", "Domestic", "Domestic"],
        })
        result = calculate_consumption_per_part_location(df)
        
        assert len(result) == 3  # PART1@LOC1, PART2@LOC1, PART1@LOC2
        assert result["part_number"].n_unique() == 2
        assert result["location"].n_unique() == 2

    def test_leap_year_handling(self):
        """Test that leap years are handled correctly."""
        from datetime import datetime
        
        df = pl.DataFrame({
            "Date": ["2023-02-28", "2024-02-29"],  # Non-leap year and leap year
            "PartNumber": ["PART1", "PART1"],
            "Location": ["LOC1", "LOC1"],
            "Quantity": [28, 29],
            "Type": ["Domestic", "Domestic"],
        })
        result = calculate_consumption_per_part_location(df)
        
        assert len(result) == 1
        row = result.to_dicts()[0]
        # total_days should be from earliest date (2023-02-28) to today
        first_date = datetime.strptime("2023-02-28", "%Y-%m-%d").date()
        today = datetime.now().date()
        expected_days = (today - first_date).days + 1
        assert row["total_days"] == expected_days
        assert row["total_quantity"] == 57  # 28 + 29
        assert row["avg_daily_consumption"] == pytest.approx(57 / expected_days, rel=1e-6)

    def test_output_schema(self):
        """Test that output has correct schema."""
        df = pl.DataFrame({
            "Date": ["2023-01-31"],
            "PartNumber": ["PART1"],
            "Location": ["LOC1"],
            "Quantity": [31],
            "Type": ["Domestic"],
        })
        result = calculate_consumption_per_part_location(df)
        
        # Original columns (required)
        expected_cols = [
            "part_number",
            "location",
            "total_quantity",
            "total_days",
            "avg_daily_consumption",
            "num_months",
            "first_date",
            "last_date",
        ]
        assert all(col in result.columns for col in expected_cols), "Missing required columns"
        
        # New sophisticated columns (added in enhancements)
        sophisticated_cols = [
            "avg_daily_consumption_lower_95ci",
            "avg_daily_consumption_upper_95ci",
            "consumption_std_error",
            "data_quality_score",
            "confidence_level",
            "has_sufficient_data",
        ]
        assert all(col in result.columns for col in sophisticated_cols), "Missing sophisticated columns"
        
        # Total should be original + sophisticated columns
        assert len(result.columns) == len(expected_cols) + len(sophisticated_cols)

    def test_output_data_types(self):
        """Test that output has correct data types."""
        df = pl.DataFrame({
            "Date": ["2023-01-31"],
            "PartNumber": ["PART1"],
            "Location": ["LOC1"],
            "Quantity": [31],
            "Type": ["Domestic"],
        })
        result = calculate_consumption_per_part_location(df)
        
        # Original columns
        assert result["part_number"].dtype == pl.Utf8
        assert result["location"].dtype == pl.Utf8
        assert result["total_quantity"].dtype == pl.Int64
        assert result["total_days"].dtype == pl.Int64
        assert result["avg_daily_consumption"].dtype == pl.Float64
        assert result["num_months"].dtype == pl.Int64  # Changed from UInt32 to Int64
        assert result["first_date"].dtype == pl.Utf8
        assert result["last_date"].dtype == pl.Utf8
        
        # New sophisticated columns
        assert result["avg_daily_consumption_lower_95ci"].dtype == pl.Float64
        assert result["avg_daily_consumption_upper_95ci"].dtype == pl.Float64
        assert result["consumption_std_error"].dtype == pl.Float64
        assert result["data_quality_score"].dtype == pl.Float64
        assert result["confidence_level"].dtype == pl.Utf8
        assert result["has_sufficient_data"].dtype == pl.Boolean

    def test_negative_quantities_filtered(self):
        """Test that negative quantities are filtered out."""
        from datetime import datetime
        
        df = pl.DataFrame({
            "Date": ["2023-01-31", "2023-02-28"],
            "PartNumber": ["PART1", "PART1"],
            "Location": ["LOC1", "LOC1"],
            "Quantity": [31, -5],  # Negative should be filtered
            "Type": ["Domestic", "Domestic"],
        })
        result = calculate_consumption_per_part_location(df)
        
        assert len(result) == 1
        row = result.to_dicts()[0]
        assert row["total_quantity"] == 31  # Only positive quantity
        # total_days should be from earliest date (2023-01-31) to today
        first_date = datetime.strptime("2023-01-31", "%Y-%m-%d").date()
        today = datetime.now().date()
        expected_days = (today - first_date).days + 1
        assert row["total_days"] == expected_days

    def test_zero_quantities_filtered(self):
        """Test that zero quantities are filtered out."""
        from datetime import datetime
        
        df = pl.DataFrame({
            "Date": ["2023-01-31", "2023-02-28"],
            "PartNumber": ["PART1", "PART1"],
            "Location": ["LOC1", "LOC1"],
            "Quantity": [31, 0],  # Zero should be filtered
            "Type": ["Domestic", "Domestic"],
        })
        result = calculate_consumption_per_part_location(df)
        
        assert len(result) == 1
        row = result.to_dicts()[0]
        assert row["total_quantity"] == 31
        # total_days should be from earliest date (2023-01-31) to today
        first_date = datetime.strptime("2023-01-31", "%Y-%m-%d").date()
        today = datetime.now().date()
        expected_days = (today - first_date).days + 1
        assert row["total_days"] == expected_days


class TestConsumptionWithRealData:
    """Tests using real data samples."""

    def test_with_sample_data(self):
        """Test with a realistic sample dataset."""
        from datetime import datetime
        
        df = pl.DataFrame({
            "Date": [
                "2022-01-31",
                "2022-02-28",
                "2022-03-31",
                "2022-04-30",
                "2022-05-31",
            ],
            "PartNumber": ["PART1", "PART1", "PART1", "PART1", "PART1"],
            "Location": ["LOC1", "LOC1", "LOC1", "LOC1", "LOC1"],
            "Quantity": [10, 20, 30, 40, 50],
            "Type": ["Domestic", "Domestic", "International", "Domestic", "Kits"],
            "SKU": ["SKU1", "SKU1", "SKU1", "SKU1", "SKU1"],
        })
        result = calculate_consumption_per_part_location(df)
        
        assert len(result) == 1
        row = result.to_dicts()[0]
        assert row["part_number"] == "PART1"
        assert row["location"] == "LOC1"
        assert row["total_quantity"] == 150  # Sum of all quantities
        # total_days should be from earliest date (2022-01-31) to today
        first_date = datetime.strptime("2022-01-31", "%Y-%m-%d").date()
        today = datetime.now().date()
        expected_days = (today - first_date).days + 1
        assert row["total_days"] == expected_days
        assert row["num_months"] == 5
        assert row["first_date"] == "2022-01-31"
        assert row["last_date"] == "2022-05-31"
        # Verify calculation: 150 / expected_days
        assert row["avg_daily_consumption"] == pytest.approx(150 / expected_days, rel=1e-6)

    def test_calculation_accuracy(self):
        """Test that calculation is mathematically correct."""
        from datetime import datetime
        
        # Case: 30 units consumed, calculate from date to today
        df = pl.DataFrame({
            "Date": ["2023-04-30"],
            "PartNumber": ["PART1"],
            "Location": ["LOC1"],
            "Quantity": [30],
            "Type": ["Domestic"],
        })
        result = calculate_consumption_per_part_location(df)
        
        row = result.to_dicts()[0]
        first_date = datetime.strptime("2023-04-30", "%Y-%m-%d").date()
        today = datetime.now().date()
        expected_days = (today - first_date).days + 1
        expected_avg = 30 / expected_days
        assert row["avg_daily_consumption"] == pytest.approx(expected_avg, rel=1e-6)

        # Case: 62 units consumed from 2023-01-31 to today
        df = pl.DataFrame({
            "Date": ["2023-01-31"],
            "PartNumber": ["PART1"],
            "Location": ["LOC1"],
            "Quantity": [62],
            "Type": ["Domestic"],
        })
        result = calculate_consumption_per_part_location(df)
        
        row = result.to_dicts()[0]
        first_date = datetime.strptime("2023-01-31", "%Y-%m-%d").date()
        today = datetime.now().date()
        expected_days = (today - first_date).days + 1
        expected_avg = 62 / expected_days
        assert row["avg_daily_consumption"] == pytest.approx(expected_avg, rel=1e-6)


@pytest.mark.integration
class TestConsumptionIntegration:
    """Integration tests using real data files."""

    def test_with_real_data_file(self):
        """Test with actual raw data file if available."""
        try:
            from src.exploration import load_raw_data
            
            df = load_raw_data("sales_history")
            result = calculate_consumption_per_part_location(df)
            
            # Verify we get results
            assert len(result) > 0
            
            # Verify structure
            assert "part_number" in result.columns
            assert "location" in result.columns
            assert "avg_daily_consumption" in result.columns
            
            # Verify all consumption values are positive
            assert result["avg_daily_consumption"].min() > 0
            
            # Verify calculation for a known example
            test = result.filter(
                (result["part_number"] == "AAV392076") & (result["location"] == "K2")
            )
            if len(test) > 0:
                row = test.to_dicts()[0]
                # Manual verification: total_quantity / total_days should equal avg_daily_consumption
                manual_calc = row["total_quantity"] / row["total_days"]
                assert abs(manual_calc - row["avg_daily_consumption"]) < 0.0001
        except FileNotFoundError:
            pytest.skip("Raw data file not found, skipping integration test")


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
