"""Pytest tests for backorder impact severity dimension calculation.

Tests cover:
- Severity score calculation based on dollar value, customer type, fill rate
- Edge cases (missing data, zero values, different customer types)
- Integration with real data samples
"""

import pytest

import polars as pl

from src.dimensions.backorder_impact_severity import calculate_backorder_impact_severity


class TestBackorderImpactSeverityBasic:
    """Tests for basic backorder impact severity calculation."""

    def test_simple_severity_calculation(self):
        """Test basic severity score calculation."""
        backorders_df = pl.DataFrame({
            "PartNumber": ["PART1"],
            "Location": ["LOC1"],
            "BackOrderDollarAmount": ["1000.00"],
            "CustomerType": ["Domestic"],
            "OrderFillRate": [0.3],  # Low fill rate = higher severity
            "QuantityBackOrdered": [50],
        })
        
        result = calculate_backorder_impact_severity(backorders_df)
        
        assert len(result) == 1
        assert result["part_number"][0] == "PART1"
        assert result["location"][0] == "LOC1"
        assert result["severity_score"][0] >= 0
        assert result["severity_score"][0] <= 100
        assert result["backorder_dollar_value"][0] == 1000.0
        assert result["fill_rate"][0] == 0.3

    def test_export_customer_higher_severity(self):
        """Test that Export customers have higher severity weight."""
        backorders_df = pl.DataFrame({
            "PartNumber": ["PART1", "PART2"],
            "Location": ["LOC1", "LOC1"],
            "BackOrderDollarAmount": ["1000.00", "1000.00"],
            "CustomerType": ["Domestic", "Export"],
            "OrderFillRate": [0.5, 0.5],
            "QuantityBackOrdered": [50, 50],
        })
        
        result = calculate_backorder_impact_severity(backorders_df)
        
        assert len(result) == 2
        export_row = result.filter(pl.col("part_number") == "PART2")
        domestic_row = result.filter(pl.col("part_number") == "PART1")
        # Export should have higher severity due to customer type weight
        assert export_row["severity_score"][0] > domestic_row["severity_score"][0]

    def test_low_fill_rate_increases_severity(self):
        """Test that low fill rate increases severity."""
        backorders_df = pl.DataFrame({
            "PartNumber": ["PART1", "PART2"],
            "Location": ["LOC1", "LOC1"],
            "BackOrderDollarAmount": ["1000.00", "1000.00"],
            "CustomerType": ["Domestic", "Domestic"],
            "OrderFillRate": [0.2, 0.8],  # Lower fill rate = higher severity
            "QuantityBackOrdered": [50, 50],
        })
        
        result = calculate_backorder_impact_severity(backorders_df)
        
        assert len(result) == 2
        low_fill = result.filter(pl.col("part_number") == "PART1")
        high_fill = result.filter(pl.col("part_number") == "PART2")
        assert low_fill["severity_score"][0] > high_fill["severity_score"][0]

    def test_higher_dollar_value_increases_severity(self):
        """Test that higher dollar value increases severity."""
        backorders_df = pl.DataFrame({
            "PartNumber": ["PART1", "PART2"],
            "Location": ["LOC1", "LOC1"],
            "BackOrderDollarAmount": ["5000.00", "500.00"],
            "CustomerType": ["Domestic", "Domestic"],
            "OrderFillRate": [0.5, 0.5],
            "QuantityBackOrdered": [50, 50],
        })
        
        result = calculate_backorder_impact_severity(backorders_df)
        
        assert len(result) == 2
        high_dollar = result.filter(pl.col("part_number") == "PART1")
        low_dollar = result.filter(pl.col("part_number") == "PART2")
        assert high_dollar["severity_score"][0] > low_dollar["severity_score"][0]

    def test_empty_dataframe(self):
        """Test handling of empty DataFrame."""
        backorders_df = pl.DataFrame({
            "PartNumber": [],
            "Location": [],
            "BackOrderDollarAmount": [],
            "CustomerType": [],
            "OrderFillRate": [],
            "QuantityBackOrdered": [],
        })
        
        result = calculate_backorder_impact_severity(backorders_df)
        
        assert len(result) == 0
        assert result.schema["part_number"] == pl.Utf8

    def test_output_schema(self):
        """Test that output has correct schema."""
        backorders_df = pl.DataFrame({
            "PartNumber": ["PART1"],
            "Location": ["LOC1"],
            "BackOrderDollarAmount": ["1000.00"],
            "CustomerType": ["Domestic"],
            "OrderFillRate": [0.5],
            "QuantityBackOrdered": [50],
        })
        
        result = calculate_backorder_impact_severity(backorders_df)
        
        expected_columns = [
            "part_number",
            "location",
            "severity_score",
            "backorder_dollar_value",
            "customer_type",
            "fill_rate",
            "quantity_backordered",
        ]
        assert list(result.columns) == expected_columns
        assert result["severity_score"].dtype == pl.Float64
        assert result["severity_score"].min() >= 0
        assert result["severity_score"].max() <= 100


@pytest.mark.integration
class TestBackorderImpactSeverityIntegration:
    """Integration tests with real data samples."""

    def test_with_real_data_files(self):
        """Test with real data structure (if files exist)."""
        try:
            from src.exploration import load_raw_data
            
            backorders_df = load_raw_data("sales_backorders")
        except FileNotFoundError:
            pytest.skip("Raw data files not found, skipping integration test")
        
        if backorders_df.is_empty():
            pytest.skip("Raw data files are empty, skipping integration test")
        
        result = calculate_backorder_impact_severity(backorders_df)
        
        # Verify we got some results
        assert len(result) > 0
        
        # Verify schema
        expected_columns = [
            "part_number",
            "location",
            "severity_score",
            "backorder_dollar_value",
            "customer_type",
            "fill_rate",
            "quantity_backordered",
        ]
        assert list(result.columns) == expected_columns
        
        # Verify severity scores are in valid range
        assert result["severity_score"].min() >= 0
        assert result["severity_score"].max() <= 100
        
        # Verify all dollar values are non-negative
        assert result["backorder_dollar_value"].min() >= 0
        
        # Verify fill rates are in valid range
        assert result["fill_rate"].min() >= 0
        assert result["fill_rate"].max() <= 1.0
