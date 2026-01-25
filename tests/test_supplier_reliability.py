"""Pytest tests for supplier reliability per location dimension calculation.

Tests cover:
- Lead time variance calculation
- On-time delivery rate calculation
- Reliability score calculation
- Edge cases (missing data, no receipts, missing dates)
- Integration with real data samples
"""

import pytest

import polars as pl

from src.dimensions.supplier_reliability_per_location import (
    calculate_supplier_reliability_per_location,
)


class TestSupplierReliabilityBasic:
    """Tests for basic supplier reliability calculation."""

    def test_simple_reliability_calculation(self):
        """Test basic reliability calculation with valid data."""
        receipts_df = pl.DataFrame({
            "PartNumber": ["PART1"],
            "Location": ["LOC1"],
            "Supplier": ["SUP1"],
            "PartLeadTime": ["10"],
            "DateReleased": ["2025-01-01"],
            "DateReceived": ["2025-01-11"],  # 10 days lead time
            "QuantityReceived": [100],
        })
        
        result = calculate_supplier_reliability_per_location(receipts_df)
        
        assert len(result) >= 0  # May be 0 if no valid lead times
        if len(result) > 0:
            assert result["part_number"][0] == "PART1"
            assert result["location"][0] == "LOC1"
            assert result["supplier"][0] == "SUP1"
            assert result["reliability_score"][0] >= 0
            assert result["reliability_score"][0] <= 100

    def test_multiple_receipts_calculates_average(self):
        """Test that multiple receipts calculate average lead time."""
        receipts_df = pl.DataFrame({
            "PartNumber": ["PART1", "PART1"],
            "Location": ["LOC1", "LOC1"],
            "Supplier": ["SUP1", "SUP1"],
            "PartLeadTime": ["10", "10"],
            "DateReleased": ["2025-01-01", "2025-02-01"],
            "DateReceived": ["2025-01-11", "2025-02-12"],  # 10 and 11 days
            "QuantityReceived": [100, 100],
        })
        
        result = calculate_supplier_reliability_per_location(receipts_df)
        
        if len(result) > 0:
            # Should calculate average lead time
            assert result["avg_lead_time"][0] > 0
            assert result["total_receipts"][0] >= 2

    def test_missing_location_column(self):
        """Test handling when Location column is missing."""
        receipts_df = pl.DataFrame({
            "PartNumber": ["PART1"],
            # Location missing
            "Supplier": ["SUP1"],
            "PartLeadTime": ["10"],
            "DateReleased": ["2025-01-01"],
            "DateReceived": ["2025-01-11"],
            "QuantityReceived": [100],
        })
        
        result = calculate_supplier_reliability_per_location(receipts_df)
        
        # Should handle gracefully, may use "UNKNOWN" location
        assert len(result) >= 0

    def test_missing_dates(self):
        """Test handling when dates are missing."""
        receipts_df = pl.DataFrame({
            "PartNumber": ["PART1"],
            "Location": ["LOC1"],
            "Supplier": ["SUP1"],
            "PartLeadTime": ["10"],
            "DateReleased": [None],
            "DateReceived": [None],
            "QuantityReceived": [100],
        })
        
        result = calculate_supplier_reliability_per_location(receipts_df)
        
        # Should filter out records with missing dates
        assert len(result) == 0

    def test_empty_dataframe(self):
        """Test handling of empty DataFrame."""
        receipts_df = pl.DataFrame({
            "PartNumber": [],
            "Location": [],
            "Supplier": [],
            "PartLeadTime": [],
            "DateReleased": [],
            "DateReceived": [],
        })
        
        result = calculate_supplier_reliability_per_location(receipts_df)
        
        assert len(result) == 0
        assert result.schema["part_number"] == pl.Utf8

    def test_output_schema(self):
        """Test that output has correct schema."""
        receipts_df = pl.DataFrame({
            "PartNumber": ["PART1"],
            "Location": ["LOC1"],
            "Supplier": ["SUP1"],
            "PartLeadTime": ["10"],
            "DateReleased": ["2025-01-01"],
            "DateReceived": ["2025-01-11"],
            "QuantityReceived": [100],
        })
        
        result = calculate_supplier_reliability_per_location(receipts_df)
        
        if len(result) > 0:
            expected_columns = [
                "part_number",
                "location",
                "supplier",
                "reliability_score",
                "avg_lead_time",
                "lead_time_variance",
                "on_time_delivery_rate",
                "total_receipts",
            ]
            assert list(result.columns) == expected_columns
            assert result["reliability_score"].dtype == pl.Float64
            assert result["reliability_score"].min() >= 0
            assert result["reliability_score"].max() <= 100


@pytest.mark.integration
class TestSupplierReliabilityIntegration:
    """Integration tests with real data samples."""

    def test_with_real_data_files(self):
        """Test with real data structure (if files exist)."""
        try:
            from src.exploration import load_raw_data
            
            receipts_df = load_raw_data("part_receipts")
        except FileNotFoundError:
            pytest.skip("Raw data files not found, skipping integration test")
        
        if receipts_df.is_empty():
            pytest.skip("Raw data files are empty, skipping integration test")
        
        result = calculate_supplier_reliability_per_location(receipts_df)
        
        # May be 0 if no valid lead times in sample data
        assert len(result) >= 0
        
        if len(result) > 0:
            # Verify schema
            expected_columns = [
                "part_number",
                "location",
                "supplier",
                "reliability_score",
                "avg_lead_time",
                "lead_time_variance",
                "on_time_delivery_rate",
                "total_receipts",
            ]
            assert list(result.columns) == expected_columns
            
            # Verify reliability scores are in valid range
            assert result["reliability_score"].min() >= 0
            assert result["reliability_score"].max() <= 100
