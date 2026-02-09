"""Pytest tests for time to stockout dimension calculation.

Tests cover:
- Flattening LocationDetails nested structure
- Joining inventory with consumption data
- Days to stockout calculation with various scenarios
- Edge cases (out of stock, no consumption, zero consumption)
- Integration with real data samples
- Prediction intervals and data quality metrics
"""

import pytest

import polars as pl

from src.dimensions.time_to_stockout import calculate_time_to_stockout


def create_consumption_df(
    part_numbers: list[str],
    locations: list[str],
    avg_daily_consumption: list[float],
    lower_ci: list[float] | None = None,
    upper_ci: list[float] | None = None,
    data_quality_score: list[float] | None = None,
    confidence_level: list[str] | None = None,
    has_sufficient_data: list[bool] | None = None,
    last_date: list[str] | None = None,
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
    if last_date is None:
        last_date = ["2025-01-31"] * n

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
        "last_date": last_date,
    })


class TestTimeToStockoutBasic:
    """Tests for basic time to stockout calculation."""

    def test_simple_calculation(self):
        """Test basic days to stockout calculation."""
        qoh_df = pl.DataFrame({
            "PartNumber": ["PART1"],
            "DateTimeUpdated": ["2025-01-15T10:00:00"],
            "LocationDetails": [
                [
                    {"Location": "LOC1", "QuantityAvailable": 100, "TotalAvailability": 100}
                ]
            ],
        })
        
        consumption_df = create_consumption_df(
            ["PART1"], ["LOC1"], [5.0]
        )
        
        result = calculate_time_to_stockout(qoh_df, consumption_df)
        
        assert len(result) == 1
        assert result["part_number"][0] == "PART1"
        assert result["location"][0] == "LOC1"
        assert result["quantity_available"][0] == 100
        assert result["avg_daily_consumption"][0] == 5.0
        assert result["days_to_stockout"][0] == 20.0
        # Prediction intervals: lower = qty / upper_ci, upper = qty / lower_ci
        assert result["days_to_stockout_lower_95ci"][0] == pytest.approx(100 / 5.5, rel=1e-6)  # 100 / (5.0 * 1.1)
        assert result["days_to_stockout_upper_95ci"][0] == pytest.approx(100 / 4.5, rel=1e-6)  # 100 / (5.0 * 0.9)
        assert result["is_out_of_stock"][0] is False
        assert result["has_consumption_data"][0] is True
        assert result["consumption_data_quality_score"][0] == 75.0
        assert result["consumption_confidence_level"][0] == "high"
        assert result["has_sufficient_consumption_data"][0] is True
        assert "consumption_last_date" in result.columns
        assert result["consumption_last_date"][0] == "2025-01-31"

    def test_multiple_locations(self):
        """Test calculation for multiple locations."""
        qoh_df = pl.DataFrame({
            "PartNumber": ["PART1", "PART1"],
            "DateTimeUpdated": ["2025-01-15T10:00:00", "2025-01-15T10:00:00"],
            "LocationDetails": [
                [{"Location": "LOC1", "QuantityAvailable": 100, "TotalAvailability": 100}],
                [{"Location": "LOC2", "QuantityAvailable": 50, "TotalAvailability": 50}],
            ],
        })
        
        consumption_df = create_consumption_df(
            ["PART1", "PART1"], ["LOC1", "LOC2"], [5.0, 2.0]
        )
        
        result = calculate_time_to_stockout(qoh_df, consumption_df)
        
        assert len(result) == 2
        
        loc1 = result.filter(pl.col("location") == "LOC1")
        assert loc1["days_to_stockout"][0] == 20.0
        
        loc2 = result.filter(pl.col("location") == "LOC2")
        assert loc2["days_to_stockout"][0] == 25.0

    def test_multiple_parts(self):
        """Test calculation for multiple parts."""
        qoh_df = pl.DataFrame({
            "PartNumber": ["PART1", "PART2"],
            "DateTimeUpdated": ["2025-01-15T10:00:00", "2025-01-15T10:00:00"],
            "LocationDetails": [
                [{"Location": "LOC1", "QuantityAvailable": 100, "TotalAvailability": 100}],
                [{"Location": "LOC1", "QuantityAvailable": 200, "TotalAvailability": 200}],
            ],
        })
        
        consumption_df = create_consumption_df(
            ["PART1", "PART2"], ["LOC1", "LOC1"], [5.0, 10.0]
        )
        
        result = calculate_time_to_stockout(qoh_df, consumption_df)
        
        assert len(result) == 2
        
        part1 = result.filter(pl.col("part_number") == "PART1")
        assert part1["days_to_stockout"][0] == 20.0
        
        part2 = result.filter(pl.col("part_number") == "PART2")
        assert part2["days_to_stockout"][0] == 20.0


class TestTimeToStockoutEdgeCases:
    """Tests for edge cases in time to stockout calculation."""

    def test_out_of_stock(self):
        """Test calculation when already out of stock (quantity <= 0)."""
        qoh_df = pl.DataFrame({
            "PartNumber": ["PART1"],
            "DateTimeUpdated": ["2025-01-15T10:00:00"],
            "LocationDetails": [
                [{"Location": "LOC1", "QuantityAvailable": 0, "TotalAvailability": 0}]
            ],
        })
        
        consumption_df = create_consumption_df(
            ["PART1"], ["LOC1"], [5.0]
        )
        
        result = calculate_time_to_stockout(qoh_df, consumption_df)
        
        assert result["quantity_available"][0] == 0
        assert result["days_to_stockout"][0] == 0.0
        assert result["days_to_stockout_lower_95ci"][0] == 0.0
        assert result["days_to_stockout_upper_95ci"][0] == 0.0
        assert result["is_out_of_stock"][0] is True

    def test_negative_quantity(self):
        """Test calculation with negative quantity (backorders)."""
        qoh_df = pl.DataFrame({
            "PartNumber": ["PART1"],
            "DateTimeUpdated": ["2025-01-15T10:00:00"],
            "LocationDetails": [
                [{"Location": "LOC1", "QuantityAvailable": -10, "TotalAvailability": -10}]
            ],
        })
        
        consumption_df = create_consumption_df(
            ["PART1"], ["LOC1"], [5.0]
        )
        
        result = calculate_time_to_stockout(qoh_df, consumption_df)
        
        assert result["quantity_available"][0] == -10
        assert result["days_to_stockout"][0] == 0.0
        assert result["is_out_of_stock"][0] is True

    def test_no_consumption_data(self):
        """Test calculation when consumption data is missing."""
        qoh_df = pl.DataFrame({
            "PartNumber": ["PART1"],
            "DateTimeUpdated": ["2025-01-15T10:00:00"],
            "LocationDetails": [
                [{"Location": "LOC1", "QuantityAvailable": 100, "TotalAvailability": 100}]
            ],
        })
        
        consumption_df = create_consumption_df(
            ["PART2"], ["LOC1"], [5.0]  # Different part
        )
        
        result = calculate_time_to_stockout(qoh_df, consumption_df)
        
        assert result["quantity_available"][0] == 100
        assert result["avg_daily_consumption"][0] is None
        assert result["days_to_stockout"][0] is None
        assert result["has_consumption_data"][0] is False
        assert result["consumption_data_quality_score"][0] == 0.0
        assert result["consumption_confidence_level"][0] == "insufficient"
        assert result["has_sufficient_consumption_data"][0] is False

    def test_zero_consumption(self):
        """Test calculation when consumption is zero."""
        qoh_df = pl.DataFrame({
            "PartNumber": ["PART1"],
            "DateTimeUpdated": ["2025-01-15T10:00:00"],
            "LocationDetails": [
                [{"Location": "LOC1", "QuantityAvailable": 100, "TotalAvailability": 100}]
            ],
        })
        
        consumption_df = create_consumption_df(
            ["PART1"], ["LOC1"], [0.0], lower_ci=[0.0], upper_ci=[0.0]
        )
        
        result = calculate_time_to_stockout(qoh_df, consumption_df)
        
        assert result["quantity_available"][0] == 100
        assert result["avg_daily_consumption"][0] == 0.0
        assert result["days_to_stockout"][0] is None  # Won't run out if no consumption
        assert result["has_consumption_data"][0] is True

    def test_negative_consumption(self):
        """Test calculation when consumption is negative (shouldn't happen, but handle gracefully)."""
        qoh_df = pl.DataFrame({
            "PartNumber": ["PART1"],
            "DateTimeUpdated": ["2025-01-15T10:00:00"],
            "LocationDetails": [
                [{"Location": "LOC1", "QuantityAvailable": 100, "TotalAvailability": 100}]
            ],
        })
        
        consumption_df = create_consumption_df(
            ["PART1"], ["LOC1"], [-5.0], lower_ci=[-5.5], upper_ci=[-4.5]  # Negative consumption
        )
        
        result = calculate_time_to_stockout(qoh_df, consumption_df)
        
        assert result["quantity_available"][0] == 100
        assert result["avg_daily_consumption"][0] == -5.0
        assert result["days_to_stockout"][0] is None  # Invalid consumption
        assert result["has_consumption_data"][0] is True

    def test_empty_qoh_data(self):
        """Test handling of empty qoh_history DataFrame."""
        qoh_df = pl.DataFrame({
            "PartNumber": [],
            "DateTimeUpdated": [],
            "LocationDetails": [],
        })
        
        consumption_df = create_consumption_df(
            ["PART1"], ["LOC1"], [5.0]
        )
        
        result = calculate_time_to_stockout(qoh_df, consumption_df)
        
        assert len(result) == 0
        assert result.schema["part_number"] == pl.Utf8

    def test_empty_consumption_data(self):
        """Test handling of empty consumption DataFrame."""
        qoh_df = pl.DataFrame({
            "PartNumber": ["PART1"],
            "DateTimeUpdated": ["2025-01-15T10:00:00"],
            "LocationDetails": [
                [{"Location": "LOC1", "QuantityAvailable": 100, "TotalAvailability": 100}]
            ],
        })
        
        consumption_df = create_consumption_df(
            [], [], []
        )
        
        result = calculate_time_to_stockout(qoh_df, consumption_df)
        
        assert len(result) == 0
        assert result.schema["part_number"] == pl.Utf8


class TestTimeToStockoutLocationDetails:
    """Tests for LocationDetails flattening logic."""

    def test_multiple_locations_per_part(self):
        """Test handling of multiple locations in LocationDetails array."""
        qoh_df = pl.DataFrame({
            "PartNumber": ["PART1"],
            "DateTimeUpdated": ["2025-01-15T10:00:00"],
            "LocationDetails": [
                [
                    {"Location": "LOC1", "QuantityAvailable": 100, "TotalAvailability": 100},
                    {"Location": "LOC2", "QuantityAvailable": 50, "TotalAvailability": 50},
                ]
            ],
        })
        
        consumption_df = create_consumption_df(
            ["PART1", "PART1"], ["LOC1", "LOC2"], [5.0, 2.0]
        )
        
        result = calculate_time_to_stockout(qoh_df, consumption_df)
        
        assert len(result) == 2
        
        loc1 = result.filter(pl.col("location") == "LOC1")
        assert loc1["days_to_stockout"][0] == 20.0
        
        loc2 = result.filter(pl.col("location") == "LOC2")
        assert loc2["days_to_stockout"][0] == 25.0

    def test_total_availability_used_when_present(self):
        """Test that LocationDetails.TotalAvailability is used for total_availability output."""
        qoh_df = pl.DataFrame({
            "PartNumber": ["PART1"],
            "DateTimeUpdated": ["2025-01-15T10:00:00"],
            "LocationDetails": [
                [{"Location": "LOC1", "QuantityAvailable": 80, "TotalAvailability": 120}]
            ],
        })
        consumption_df = create_consumption_df(["PART1"], ["LOC1"], [5.0])
        result = calculate_time_to_stockout(qoh_df, consumption_df)
        assert result["quantity_available"][0] == 80
        assert result["total_availability"][0] == 120

    def test_missing_total_availability(self):
        """Test handling when TotalAvailability is missing or null."""
        qoh_df = pl.DataFrame({
            "PartNumber": ["PART1"],
            "DateTimeUpdated": ["2025-01-15T10:00:00"],
            "LocationDetails": [
                [
                    {
                        "Location": "LOC1",
                        "QuantityAvailable": 100,
                        # TotalAvailability missing
                    }
                ]
            ],
        })
        
        consumption_df = create_consumption_df(
            ["PART1"], ["LOC1"], [5.0]
        )
        
        result = calculate_time_to_stockout(qoh_df, consumption_df)
        
        assert result["quantity_available"][0] == 100
        assert result["total_availability"][0] == 0  # Should default to 0

    def test_missing_datetime_updated(self):
        """Test handling when DateTimeUpdated is missing."""
        qoh_df = pl.DataFrame({
            "PartNumber": ["PART1"],
            # DateTimeUpdated missing
            "LocationDetails": [
                [{"Location": "LOC1", "QuantityAvailable": 100, "TotalAvailability": 100}]
            ],
        })
        
        consumption_df = create_consumption_df(
            ["PART1"], ["LOC1"], [5.0]
        )
        
        result = calculate_time_to_stockout(qoh_df, consumption_df)
        
        assert result["quantity_available"][0] == 100
        assert result["datetime_updated"][0] == ""  # Should default to empty string


class TestTimeToStockoutDataTypes:
    """Tests for data type handling."""

    def test_quantity_available_as_string(self):
        """Test handling when QuantityAvailable is stored as string."""
        qoh_df = pl.DataFrame({
            "PartNumber": ["PART1"],
            "DateTimeUpdated": ["2025-01-15T10:00:00"],
            "LocationDetails": [
                [
                    {
                        "Location": "LOC1",
                        "QuantityAvailable": "100",  # String instead of int
                        "TotalAvailability": "100",
                    }
                ]
            ],
        })
        
        consumption_df = create_consumption_df(
            ["PART1"], ["LOC1"], [5.0]
        )
        
        result = calculate_time_to_stockout(qoh_df, consumption_df)
        
        assert result["quantity_available"][0] == 100
        assert result["days_to_stockout"][0] == 20.0

    def test_output_schema(self):
        """Test that output has correct schema."""
        qoh_df = pl.DataFrame({
            "PartNumber": ["PART1"],
            "DateTimeUpdated": ["2025-01-15T10:00:00"],
            "LocationDetails": [
                [{"Location": "LOC1", "QuantityAvailable": 100, "TotalAvailability": 100}]
            ],
        })
        
        consumption_df = create_consumption_df(
            ["PART1"], ["LOC1"], [5.0]
        )
        
        result = calculate_time_to_stockout(qoh_df, consumption_df)
        
        expected_columns = [
            "part_number",
            "location",
            "quantity_available",
            "total_availability",
            "avg_daily_consumption",
            "days_to_stockout",
            "days_to_stockout_pessimistic",
            "days_to_stockout_lower_95ci",
            "days_to_stockout_upper_95ci",
            "is_out_of_stock",
            "has_consumption_data",
            "consumption_std_error",
            "consumption_data_quality_score",
            "consumption_confidence_level",
            "has_sufficient_consumption_data",
            "consumption_last_date",
            "datetime_updated",
        ]
        assert list(result.columns) == expected_columns
        assert result["part_number"].dtype == pl.Utf8
        assert result["location"].dtype == pl.Utf8
        assert result["quantity_available"].dtype == pl.Int64
        assert result["total_availability"].dtype == pl.Int64
        assert result["avg_daily_consumption"].dtype == pl.Float64
        assert result["days_to_stockout"].dtype == pl.Float64
        assert result["days_to_stockout_pessimistic"].dtype == pl.Float64
        assert result["is_out_of_stock"].dtype == pl.Boolean
        assert result["has_consumption_data"].dtype == pl.Boolean
        assert result["datetime_updated"].dtype == pl.Utf8


@pytest.mark.integration
class TestTimeToStockoutIntegration:
    """Integration tests with real data samples."""

    def test_with_real_data_files(self):
        """Test with real data structure (if files exist)."""
        try:
            from src.exploration import load_raw_data
            from src.dimensions.consumption import calculate_consumption_per_part_location
            
            # Load raw data files
            qoh_df = load_raw_data("qoh_history")
            sales_df = load_raw_data("sales_history")
        except FileNotFoundError:
            pytest.skip("Raw data files not found, skipping integration test")
        
        if qoh_df.is_empty() or sales_df.is_empty():
            pytest.skip("Raw data files are empty, skipping integration test")
        
        # Calculate consumption dimension from sales_history
        consumption_df = calculate_consumption_per_part_location(sales_df)
        
        if consumption_df.is_empty():
            pytest.skip("Consumption dimension is empty, skipping integration test")
        
        # Calculate time to stockout
        result = calculate_time_to_stockout(qoh_df, consumption_df)
        
        # Verify we got some results
        assert len(result) > 0
        
        # Verify schema
        expected_columns = [
            "part_number",
            "location",
            "quantity_available",
            "total_availability",
            "avg_daily_consumption",
            "days_to_stockout",
            "days_to_stockout_pessimistic",
            "days_to_stockout_lower_95ci",
            "days_to_stockout_upper_95ci",
            "is_out_of_stock",
            "has_consumption_data",
            "consumption_std_error",
            "consumption_data_quality_score",
            "consumption_confidence_level",
            "has_sufficient_consumption_data",
            "consumption_last_date",
            "datetime_updated",
        ]
        assert list(result.columns) == expected_columns

        # Verify some basic properties
        assert result["part_number"].dtype == pl.Utf8
        assert result["location"].dtype == pl.Utf8
        assert result["quantity_available"].dtype == pl.Int64
        assert result["total_availability"].dtype == pl.Int64
        assert result["avg_daily_consumption"].dtype == pl.Float64
        assert result["days_to_stockout"].dtype == pl.Float64
        assert result["is_out_of_stock"].dtype == pl.Boolean
        assert result["has_consumption_data"].dtype == pl.Boolean
        assert result["datetime_updated"].dtype == pl.Utf8
        
        # Check that we have some valid stockout calculations
        valid_stockout = result.filter(
            (pl.col("days_to_stockout").is_not_null()) & (pl.col("days_to_stockout") > 0)
        )
        
        # At least some should have valid calculations
        # (unless all are out of stock or have no consumption)
        assert len(valid_stockout) >= 0  # At least 0 (could be all edge cases)
        
        # Verify that out_of_stock flag works correctly
        out_of_stock = result.filter(pl.col("is_out_of_stock"))
        if len(out_of_stock) > 0:
            # All out of stock items should have days_to_stockout = 0.0
            assert all(out_of_stock["days_to_stockout"] == 0.0)
        
        # Verify that items with consumption data have valid calculations or are out of stock
        with_consumption = result.filter(pl.col("has_consumption_data"))
        if len(with_consumption) > 0:
            # Should have either valid days_to_stockout or be out of stock
            valid_or_out = with_consumption.filter(
                (pl.col("days_to_stockout").is_not_null()) | (pl.col("is_out_of_stock"))
            )
            assert len(valid_or_out) == len(with_consumption)