"""Pytest tests for location priority dimension calculation.

Tests cover:
- Priority score calculation based on backorder dollar value, customer type, fill rate
- Edge cases (missing data, zero values, different customer types)
- Integration with parts_out_of_stock
- Integration with real data samples
"""

import pytest

import polars as pl

from src.dimensions.location_priority import calculate_location_priority


class TestLocationPriorityBasic:
    """Tests for basic location priority calculation."""

    def test_simple_priority_calculation(self):
        """Test basic priority score calculation."""
        backorders_df = pl.DataFrame({
            "PartNumber": ["PART1"],
            "Location": ["LOC1"],
            "BackOrderDollarAmount": ["100.00"],
            "CustomerType": ["Domestic"],
            "OrderFillRate": [0.5],  # Low fill rate = higher priority
            "QuantityBackOrdered": [10],
        })
        
        result = calculate_location_priority(backorders_df, None)
        
        assert len(result) == 1
        assert result["part_number"][0] == "PART1"
        assert result["location"][0] == "LOC1"
        assert result["priority_score"][0] >= 0
        assert result["priority_score"][0] <= 100
        assert result["backorder_dollar_value"][0] == 100.0
        assert result["fill_rate_impact"][0] == 0.5  # 1.0 - 0.5

    def test_different_customer_types(self):
        """Test that different customer types have different priority weights."""
        backorders_df = pl.DataFrame({
            "PartNumber": ["PART1", "PART2"],
            "Location": ["LOC1", "LOC1"],
            "BackOrderDollarAmount": ["100.00", "100.00"],
            "CustomerType": ["Domestic", "Export"],
            "OrderFillRate": [0.5, 0.5],
            "QuantityBackOrdered": [10, 10],
        })
        
        result = calculate_location_priority(backorders_df, None)
        
        assert len(result) == 2
        # Export should have higher customer_type_priority than Domestic
        export_row = result.filter(pl.col("part_number") == "PART2")
        domestic_row = result.filter(pl.col("part_number") == "PART1")
        assert export_row["customer_type_priority"][0] > domestic_row["customer_type_priority"][0]

    def test_low_fill_rate_increases_priority(self):
        """Test that low fill rate increases priority."""
        backorders_df = pl.DataFrame({
            "PartNumber": ["PART1", "PART2"],
            "Location": ["LOC1", "LOC1"],
            "BackOrderDollarAmount": ["100.00", "100.00"],
            "CustomerType": ["Domestic", "Domestic"],
            "OrderFillRate": [0.2, 0.8],  # Lower fill rate = higher priority
            "QuantityBackOrdered": [10, 10],
        })
        
        result = calculate_location_priority(backorders_df, None)
        
        assert len(result) == 2
        low_fill = result.filter(pl.col("part_number") == "PART1")
        high_fill = result.filter(pl.col("part_number") == "PART2")
        assert low_fill["fill_rate_impact"][0] > high_fill["fill_rate_impact"][0]
        assert low_fill["priority_score"][0] > high_fill["priority_score"][0]

    def test_with_parts_out_of_stock(self):
        """Test integration with parts_out_of_stock dimension."""
        backorders_df = pl.DataFrame({
            "PartNumber": ["PART1", "PART2"],
            "Location": ["LOC1", "LOC1"],
            "BackOrderDollarAmount": ["100.00", "100.00"],
            "CustomerType": ["Domestic", "Domestic"],
            "OrderFillRate": [0.5, 0.5],
            "QuantityBackOrdered": [10, 10],
        })
        
        parts_out_of_stock_df = pl.DataFrame({
            "part_number": ["PART1"],
            "location": ["LOC1"],
            "quantity_available": [0],
            "total_availability": [0],
            "datetime_updated": ["2025-01-15T10:00:00"],
        })
        
        result = calculate_location_priority(backorders_df, parts_out_of_stock_df)
        
        assert len(result) == 2
        part1 = result.filter(pl.col("part_number") == "PART1")
        part2 = result.filter(pl.col("part_number") == "PART2")
        assert part1["is_out_of_stock"][0] is True
        assert part2["is_out_of_stock"][0] is False

    def test_parsing_dollar_amounts(self):
        """Test parsing of dollar amounts stored as strings."""
        import pytest
        
        backorders_df = pl.DataFrame({
            "PartNumber": ["PART1", "PART2"],
            "Location": ["LOC1", "LOC1"],
            "BackOrderDollarAmount": ["$1,000.50", "500.00"],  # Different formats
            "CustomerType": ["Domestic", "Domestic"],
            "OrderFillRate": [0.5, 0.5],
            "QuantityBackOrdered": [10, 10],
        })
        
        result = calculate_location_priority(backorders_df, None)
        
        assert len(result) == 2
        
        # Filter by part_number to avoid order dependency issues
        # Row order may not be preserved after aggregation
        part1_result = result.filter(pl.col("part_number") == "PART1")
        part2_result = result.filter(pl.col("part_number") == "PART2")
        
        assert len(part1_result) == 1
        assert len(part2_result) == 1
        
        # Use approximate comparison for floating point values to avoid precision issues
        # PART1 should have $1,000.50 parsed correctly
        assert part1_result["backorder_dollar_value"][0] == pytest.approx(1000.50, rel=1e-6)
        # PART2 should have 500.00 parsed correctly
        assert part2_result["backorder_dollar_value"][0] == pytest.approx(500.0, rel=1e-6)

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
        
        result = calculate_location_priority(backorders_df, None)
        
        assert len(result) == 0
        assert result.schema["part_number"] == pl.Utf8

    def test_output_schema(self):
        """Test that output has correct schema."""
        backorders_df = pl.DataFrame({
            "PartNumber": ["PART1"],
            "Location": ["LOC1"],
            "BackOrderDollarAmount": ["100.00"],
            "CustomerType": ["Domestic"],
            "OrderFillRate": [0.5],
            "QuantityBackOrdered": [10],
        })
        
        result = calculate_location_priority(backorders_df, None)
        
        expected_columns = [
            "part_number",
            "location",
            "priority_score",
            "backorder_dollar_value",
            "customer_type_priority",
            "fill_rate_impact",
            "quantity_backordered",
            "is_out_of_stock",
        ]
        assert list(result.columns) == expected_columns
        assert result["priority_score"].dtype == pl.Float64
        assert result["priority_score"].min() >= 0
        assert result["priority_score"].max() <= 100


@pytest.mark.integration
class TestLocationPriorityIntegration:
    """Integration tests with real data samples."""

    def test_with_real_data_files(self):
        """Test with real data structure (if files exist)."""
        try:
            from src.exploration import load_raw_data
            from src.dimensions.parts_out_of_stock import calculate_parts_out_of_stock
            
            backorders_df = load_raw_data("sales_backorders")
            qoh_df = load_raw_data("qoh_history")
        except FileNotFoundError:
            pytest.skip("Raw data files not found, skipping integration test")
        
        if backorders_df.is_empty():
            pytest.skip("Raw data files are empty, skipping integration test")
        
        # Calculate parts_out_of_stock for integration
        parts_out_of_stock_df = calculate_parts_out_of_stock(qoh_df) if not qoh_df.is_empty() else None
        
        result = calculate_location_priority(backorders_df, parts_out_of_stock_df)
        
        # Verify we got some results
        assert len(result) > 0
        
        # Verify schema
        expected_columns = [
            "part_number",
            "location",
            "priority_score",
            "backorder_dollar_value",
            "customer_type_priority",
            "fill_rate_impact",
            "quantity_backordered",
            "is_out_of_stock",
        ]
        assert list(result.columns) == expected_columns
        
        # Verify priority scores are in valid range
        assert result["priority_score"].min() >= 0
        assert result["priority_score"].max() <= 100
        
        # Verify all dollar values are non-negative
        assert result["backorder_dollar_value"].min() >= 0
        
        # Verify fill rate impact is in valid range
        assert result["fill_rate_impact"].min() >= 0
        assert result["fill_rate_impact"].max() <= 1.0
