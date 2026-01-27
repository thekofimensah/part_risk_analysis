"""Pytest tests for parts out of stock dimension calculation.

Tests cover:
- Basic out of stock identification
- Edge cases (negative quantities, multiple locations, missing fields)
- Multiple snapshots (most recent selection)
- Integration with real data samples
"""

import pytest

import polars as pl

from src.dimensions.parts_out_of_stock import calculate_parts_out_of_stock


class TestPartsOutOfStockBasic:
    """Tests for basic parts out of stock calculation."""

    def test_simple_out_of_stock(self):
        """Test basic out of stock identification."""
        qoh_df = pl.DataFrame({
            "PartNumber": ["PART1"],
            "DateTimeUpdated": ["2025-01-15T10:00:00"],
            "LocationDetails": [
                [
                    {"Location": "LOC1", "QuantityAvailable": 0, "TotalAvailability": 0}
                ]
            ],
        })
        
        result = calculate_parts_out_of_stock(qoh_df)
        
        assert len(result) == 1
        assert result["part_number"][0] == "PART1"
        assert result["location"][0] == "LOC1"
        assert result["quantity_available"][0] == 0
        assert "datetime_updated" in result.columns

    def test_negative_quantity(self):
        """Test with negative quantity (backorders)."""
        qoh_df = pl.DataFrame({
            "PartNumber": ["PART1"],
            "DateTimeUpdated": ["2025-01-15T10:00:00"],
            "LocationDetails": [
                [
                    {"Location": "LOC1", "QuantityAvailable": -10, "TotalAvailability": -10}
                ]
            ],
        })
        
        result = calculate_parts_out_of_stock(qoh_df)
        
        assert len(result) == 1
        assert result["quantity_available"][0] == -10

    def test_not_out_of_stock(self):
        """Test that positive quantities are not included."""
        qoh_df = pl.DataFrame({
            "PartNumber": ["PART1"],
            "DateTimeUpdated": ["2025-01-15T10:00:00"],
            "LocationDetails": [
                [
                    {"Location": "LOC1", "QuantityAvailable": 100, "TotalAvailability": 100}
                ]
            ],
        })
        
        result = calculate_parts_out_of_stock(qoh_df)
        
        assert len(result) == 0

    def test_empty_dataframe(self):
        """Test handling of empty DataFrame."""
        qoh_df = pl.DataFrame({
            "PartNumber": [],
            "DateTimeUpdated": [],
            "LocationDetails": [],
        })
        
        result = calculate_parts_out_of_stock(qoh_df)
        
        assert len(result) == 0
        assert result.schema["part_number"] == pl.Utf8

    def test_multiple_locations(self):
        """Test with multiple locations, some out of stock."""
        qoh_df = pl.DataFrame({
            "PartNumber": ["PART1", "PART1"],
            "DateTimeUpdated": ["2025-01-15T10:00:00", "2025-01-15T10:00:00"],
            "LocationDetails": [
                [{"Location": "LOC1", "QuantityAvailable": 0, "TotalAvailability": 0}],
                [{"Location": "LOC2", "QuantityAvailable": 100, "TotalAvailability": 100}],
            ],
        })
        
        result = calculate_parts_out_of_stock(qoh_df)
        
        assert len(result) == 1
        assert result["location"][0] == "LOC1"
        assert result["quantity_available"][0] == 0

    def test_multiple_snapshots_uses_latest(self):
        """Test that most recent snapshot is used when multiple exist."""
        qoh_df = pl.DataFrame({
            "PartNumber": ["PART1", "PART1"],
            "DateTimeUpdated": ["2025-01-10T10:00:00", "2025-01-15T10:00:00"],
            "LocationDetails": [
                [{"Location": "LOC1", "QuantityAvailable": 50, "TotalAvailability": 50}],
                [{"Location": "LOC1", "QuantityAvailable": 0, "TotalAvailability": 0}],
            ],
        })
        
        result = calculate_parts_out_of_stock(qoh_df)
        
        assert len(result) == 1
        assert result["quantity_available"][0] == 0  # Should use latest (out of stock)

    def test_missing_total_availability(self):
        """Test handling when TotalAvailability is missing."""
        qoh_df = pl.DataFrame({
            "PartNumber": ["PART1"],
            "DateTimeUpdated": ["2025-01-15T10:00:00"],
            "LocationDetails": [
                [
                    {
                        "Location": "LOC1",
                        "QuantityAvailable": 0,
                        # TotalAvailability missing
                    }
                ]
            ],
        })
        
        result = calculate_parts_out_of_stock(qoh_df)
        
        assert len(result) == 1
        assert result["quantity_available"][0] == 0
        assert result["total_availability"][0] == 0  # Should default to 0

    def test_missing_datetime_updated(self):
        """Test handling when DateTimeUpdated is missing."""
        qoh_df = pl.DataFrame({
            "PartNumber": ["PART1"],
            # DateTimeUpdated missing
            "LocationDetails": [
                [{"Location": "LOC1", "QuantityAvailable": 0, "TotalAvailability": 0}]
            ],
        })
        
        result = calculate_parts_out_of_stock(qoh_df)
        
        assert len(result) == 1
        assert result["quantity_available"][0] == 0
        assert result["datetime_updated"][0] == ""  # Should default to empty string

    def test_output_schema(self):
        """Test that output has correct schema."""
        qoh_df = pl.DataFrame({
            "PartNumber": ["PART1"],
            "DateTimeUpdated": ["2025-01-15T10:00:00"],
            "LocationDetails": [
                [{"Location": "LOC1", "QuantityAvailable": 0, "TotalAvailability": 0}]
            ],
        })
        
        result = calculate_parts_out_of_stock(qoh_df)
        
        expected_columns = [
            "part_number",
            "location",
            "quantity_available",
            "total_availability",
            "datetime_updated",
        ]
        assert list(result.columns) == expected_columns
        assert result["part_number"].dtype == pl.Utf8
        assert result["location"].dtype == pl.Utf8
        assert result["quantity_available"].dtype == pl.Int64
        assert result["total_availability"].dtype == pl.Int64
        assert result["datetime_updated"].dtype == pl.Utf8


@pytest.mark.integration
class TestPartsOutOfStockIntegration:
    """Integration tests with real data samples."""

    def test_with_real_data_files(self):
        """Test with real data structure (if files exist)."""
        try:
            from src.exploration import load_raw_data
            
            qoh_df = load_raw_data("qoh_history")
        except FileNotFoundError:
            pytest.skip("Raw data files not found, skipping integration test")
        
        if qoh_df.is_empty():
            pytest.skip("Raw data files are empty, skipping integration test")
        
        result = calculate_parts_out_of_stock(qoh_df)
        
        # Verify we got some results (may be 0 if no parts are out of stock)
        assert len(result) >= 0
        
        # Verify schema
        expected_columns = [
            "part_number",
            "location",
            "quantity_available",
            "total_availability",
            "datetime_updated",
        ]
        assert list(result.columns) == expected_columns
        
        # Verify all results are actually out of stock (quantity <= 0)
        if len(result) > 0:
            assert all(result["quantity_available"] <= 0)
        
        # Verify data types
        assert result["part_number"].dtype == pl.Utf8
        assert result["location"].dtype == pl.Utf8
        assert result["quantity_available"].dtype == pl.Int64
        assert result["total_availability"].dtype == pl.Int64
        assert result["datetime_updated"].dtype == pl.Utf8
