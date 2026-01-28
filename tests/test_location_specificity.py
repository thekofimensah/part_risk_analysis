"""Tests to verify all dimensions are location-specific.

Ensures that dimensions calculate metrics per part per location,
not just per part.
"""

import pytest

import polars as pl

from src.dimensions.backorder_impact_severity import calculate_backorder_impact_severity
from src.dimensions.consumption import calculate_consumption_per_part_location
from src.dimensions.consumption_velocity import calculate_consumption_velocity
from src.dimensions.location_priority import calculate_location_priority
from src.dimensions.parts_out_of_stock import calculate_parts_out_of_stock
from src.dimensions.reorder_recommendation import calculate_reorder_recommendation


class TestLocationSpecificity:
    """Tests to verify dimensions are location-specific."""

    def test_consumption_is_location_specific(self):
        """Test that consumption dimension calculates per part per location."""
        sales_df = pl.DataFrame({
            "PartNumber": ["PART1", "PART1", "PART2", "PART2"],
            "Location": ["LOC1", "LOC2", "LOC1", "LOC2"],
            "Date": ["2024-01-31", "2024-01-31", "2024-01-31", "2024-01-31"],
            "Quantity": [100, 200, 300, 400],
            "Type": ["All", "All", "All", "All"],
        })
        
        result = calculate_consumption_per_part_location(sales_df)
        
        # Should have 4 rows (2 parts × 2 locations)
        assert len(result) == 4
        assert set(result["part_number"].to_list()) == {"PART1", "PART2"}
        assert set(result["location"].to_list()) == {"LOC1", "LOC2"}
        
        # Verify each part-location combination is separate
        part1_loc1 = result.filter(
            (pl.col("part_number") == "PART1") & (pl.col("location") == "LOC1")
        )
        part1_loc2 = result.filter(
            (pl.col("part_number") == "PART1") & (pl.col("location") == "LOC2")
        )
        assert len(part1_loc1) == 1
        assert len(part1_loc2) == 1
        assert part1_loc1["total_quantity"][0] == 100
        assert part1_loc2["total_quantity"][0] == 200

    def test_consumption_velocity_is_location_specific(self):
        """Test that consumption velocity is location-specific."""
        sales_df = pl.DataFrame({
            "PartNumber": ["PART1", "PART1", "PART1", "PART1"],
            "Location": ["LOC1", "LOC1", "LOC2", "LOC2"],
            "Date": ["2024-01-31", "2024-02-29", "2024-01-31", "2024-02-29"],
            "Quantity": [10, 20, 30, 40],
            "Type": ["All", "All", "All", "All"],
        })
        
        result = calculate_consumption_velocity(sales_df)
        
        # Should have 2 rows (1 part × 2 locations)
        assert len(result) == 2
        assert set(result["location"].to_list()) == {"LOC1", "LOC2"}
        
        # Verify different locations have different consumption
        loc1 = result.filter(pl.col("location") == "LOC1")
        loc2 = result.filter(pl.col("location") == "LOC2")
        assert loc1["avg_monthly_consumption"][0] == 15.0  # (10 + 20) / 2
        assert loc2["avg_monthly_consumption"][0] == 35.0  # (30 + 40) / 2

    def test_backorder_impact_severity_is_location_specific(self):
        """Test that backorder impact severity is location-specific."""
        backorders_df = pl.DataFrame({
            "PartNumber": ["PART1", "PART1"],
            "Location": ["LOC1", "LOC2"],
            "BackOrderDollarAmount": ["1000.00", "2000.00"],
            "CustomerType": ["Domestic", "Domestic"],
            "OrderFillRate": [0.5, 0.5],
            "QuantityBackOrdered": [10, 20],
        })
        
        result = calculate_backorder_impact_severity(backorders_df)
        
        # Should have 2 rows (1 part × 2 locations)
        assert len(result) == 2
        assert set(result["location"].to_list()) == {"LOC1", "LOC2"}
        
        # Verify different locations have different dollar values
        loc1 = result.filter(pl.col("location") == "LOC1")
        loc2 = result.filter(pl.col("location") == "LOC2")
        assert loc1["backorder_dollar_value"][0] == 1000.0
        assert loc2["backorder_dollar_value"][0] == 2000.0

    def test_location_priority_is_location_specific(self):
        """Test that location priority is location-specific."""
        backorders_df = pl.DataFrame({
            "PartNumber": ["PART1", "PART1"],
            "Location": ["LOC1", "LOC2"],
            "BackOrderDollarAmount": ["1000.00", "2000.00"],
            "CustomerType": ["Domestic", "Domestic"],
            "OrderFillRate": [0.5, 0.5],
            "QuantityBackOrdered": [10, 20],
        })
        
        result = calculate_location_priority(backorders_df, None)
        
        # Should have 2 rows (1 part × 2 locations)
        assert len(result) == 2
        assert set(result["location"].to_list()) == {"LOC1", "LOC2"}
        
        # Verify different locations have different priorities
        loc1 = result.filter(pl.col("location") == "LOC1")
        loc2 = result.filter(pl.col("location") == "LOC2")
        assert loc1["backorder_dollar_value"][0] == 1000.0
        assert loc2["backorder_dollar_value"][0] == 2000.0
        # Higher dollar value should have higher priority
        assert loc2["priority_score"][0] > loc1["priority_score"][0]

    def test_parts_out_of_stock_is_location_specific(self):
        """Test that parts out of stock is location-specific."""
        qoh_df = pl.DataFrame({
            "PartNumber": ["PART1", "PART1"],
            "DateTimeUpdated": ["2025-01-15T10:00:00", "2025-01-15T10:00:00"],
            "LocationDetails": [
                [{"Location": "LOC1", "QuantityAvailable": 0, "TotalAvailability": 0}],
                [{"Location": "LOC2", "QuantityAvailable": 100, "TotalAvailability": 100}],
            ],
        })
        
        result = calculate_parts_out_of_stock(qoh_df)
        
        # Should have 1 row (only LOC1 is out of stock)
        assert len(result) == 1
        assert result["location"][0] == "LOC1"
        assert result["part_number"][0] == "PART1"

    def test_reorder_recommendation_preserves_location(self):
        """Test that reorder recommendation preserves location from time_to_stockout."""
        time_to_stockout_df = pl.DataFrame({
            "part_number": ["PART1", "PART1"],
            "location": ["LOC1", "LOC2"],
            "total_availability": [50, 80],
            "days_to_stockout": [10.0, 20.0],
            "days_to_stockout_lower_95ci": [9.0, 18.0],  # Worst case
            "days_to_stockout_upper_95ci": [11.0, 22.0],  # Best case
            "is_out_of_stock": [False, False],
            "has_consumption_data": [True, True],
            "consumption_std_error": [0.1, 0.1],
            "consumption_data_quality_score": [75.0, 75.0],
            "consumption_confidence_level": ["high", "high"],
            "has_sufficient_consumption_data": [True, True],
            "avg_daily_consumption": [1.0, 1.0],
            "consumption_last_date": ["2025-01-31", "2025-01-31"],
        })
        
        part_receipts_df = pl.DataFrame({
            "PartNumber": ["PART1"],
            "PartLeadTime": ["15"],
        })
        
        result = calculate_reorder_recommendation(time_to_stockout_df, part_receipts_df)
        
        # Should have 2 rows (1 part × 2 locations)
        assert len(result) == 2
        assert set(result["location"].to_list()) == {"LOC1", "LOC2"}
        
        # Verify location is preserved
        loc1 = result.filter(pl.col("location") == "LOC1")
        loc2 = result.filter(pl.col("location") == "LOC2")
        assert loc1["total_availability"][0] == 50
        assert loc2["total_availability"][0] == 80
        assert loc1["days_to_stockout"][0] == 10.0
        assert loc2["days_to_stockout"][0] == 20.0
        # LOC1 should recommend reorder (10 < 15), LOC2 should not (20 > 15)
        assert loc1["recommend_reorder"][0] is True
        assert loc2["recommend_reorder"][0] is False
        
        # Verify sophisticated columns are preserved
        assert loc1["days_to_stockout_lower_95ci"][0] == 9.0
        assert loc1["days_to_stockout_upper_95ci"][0] == 11.0
        assert loc2["days_to_stockout_lower_95ci"][0] == 18.0
        assert loc2["days_to_stockout_upper_95ci"][0] == 22.0
        assert loc1["consumption_data_quality_score"][0] == 75.0
        assert loc1["consumption_confidence_level"][0] == "high"
        assert loc1["has_sufficient_consumption_data"][0] is True