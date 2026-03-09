"""Pytest tests for PO coverage adequacy dimension calculation.

Tests cover:
- PO coverage calculation (outstanding + expected arrivals vs consumption)
- Edge cases (no POs, no arrivals, missing data)
- Integration with real data samples
"""

import pytest

import polars as pl

from src.dimensions.po_coverage_adequacy import calculate_po_coverage_adequacy


def create_consumption_df(
    part_numbers: list[str],
    locations: list[str],
    avg_daily_consumption: list[float],
    lower_ci: list[float] | None = None,
    upper_ci: list[float] | None = None,
) -> pl.DataFrame:
    """Helper to create consumption DataFrame with sophisticated columns."""
    n = len(part_numbers)
    if lower_ci is None:
        lower_ci = [c * 0.9 for c in avg_daily_consumption]  # Default: 10% lower
    if upper_ci is None:
        upper_ci = [c * 1.1 for c in avg_daily_consumption]  # Default: 10% higher
    
    return pl.DataFrame({
        "part_number": part_numbers,
        "location": locations,
        "avg_daily_consumption": avg_daily_consumption,
        "avg_daily_consumption_lower_95ci": lower_ci,
        "avg_daily_consumption_upper_95ci": upper_ci,
    })


class TestPOCoverageAdequacyBasic:
    """Tests for basic PO coverage adequacy calculation."""

    def test_adequate_coverage(self):
        """Test when PO coverage is adequate."""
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
                            {"ExpectedArrivalDate": future_date, "ExpectedArrivalQty": "200"}
                        ],
                    }
                ]
            ],
        })
        
        part_receipts_df = pl.DataFrame({
            "PartNumber": ["PART1"],
            "Location": ["LOC1"],
            "QuantityRemaining": [50],  # Outstanding PO
        })
        
        consumption_df = create_consumption_df(
            ["PART1"], ["LOC1"], [5.0]  # 5 units per day
        )
        
        result = calculate_po_coverage_adequacy(
            time_to_stockout_df, sales_backorders_df, part_receipts_df, consumption_df
        )
        
        assert len(result) == 1
        # Total PO: 50 (outstanding) + 200 (expected) = 250
        # Consumption until arrival (45 days * 5) = 225
        # Coverage ratio: 250 / 225 > 1.0, so adequate
        assert result["coverage_adequate"][0] is True
        assert result["coverage_ratio"][0] >= 1.0

    def test_inadequate_coverage(self):
        """Test when PO coverage is inadequate."""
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
        
        part_receipts_df = pl.DataFrame({
            "PartNumber": ["PART1"],
            "Location": ["LOC1"],
            "QuantityRemaining": [0],  # No outstanding PO
        })
        
        consumption_df = create_consumption_df(
            ["PART1"], ["LOC1"], [5.0]  # 5 units per day
        )
        
        result = calculate_po_coverage_adequacy(
            time_to_stockout_df, sales_backorders_df, part_receipts_df, consumption_df
        )
        
        assert len(result) == 1
        # Total PO: 0 + 50 = 50
        # Consumption until arrival (45 days * 5) = 225
        # Coverage ratio: 50 / 225 < 1.0, so inadequate
        assert result["coverage_adequate"][0] is False
        assert result["coverage_ratio"][0] < 1.0

    def test_no_pos(self):
        """Test when there are no POs."""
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
        
        part_receipts_df = pl.DataFrame({
            "PartNumber": ["PART1"],
            "Location": ["LOC1"],
            "QuantityRemaining": [0],
        })
        
        consumption_df = create_consumption_df(
            ["PART1"], ["LOC1"], [5.0]
        )
        
        result = calculate_po_coverage_adequacy(
            time_to_stockout_df, sales_backorders_df, part_receipts_df, consumption_df
        )
        
        assert len(result) == 1
        assert result["coverage_adequate"][0] is False
        assert result["outstanding_po_quantity"][0] == 0
        assert result["days_until_arrival"][0] == 0  # No arrivals, so days_until_arrival is 0
        # Verify sophisticated columns exist
        assert "consumption_until_arrival_lower_95ci" in result.columns
        assert "consumption_until_arrival_upper_95ci" in result.columns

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
        
        part_receipts_df = pl.DataFrame({
            "PartNumber": [],
            "Location": [],
            "QuantityRemaining": [],
        })
        
        consumption_df = create_consumption_df([], [], [])
        
        result = calculate_po_coverage_adequacy(
            time_to_stockout_df, sales_backorders_df, part_receipts_df, consumption_df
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
        
        part_receipts_df = pl.DataFrame({
            "PartNumber": ["PART1"],
            "Location": ["LOC1"],
            "QuantityRemaining": [0],
        })
        
        consumption_df = create_consumption_df(
            ["PART1"], ["LOC1"], [5.0]
        )
        
        result = calculate_po_coverage_adequacy(
            time_to_stockout_df, sales_backorders_df, part_receipts_df, consumption_df
        )
        
        expected_columns = [
            "part_number",
            "location",
            "coverage_adequate",
            "coverage_marginal",
            "outstanding_po_quantity",
            "days_until_arrival",
            "consumption_until_arrival",
            "consumption_until_arrival_lower_95ci",
            "consumption_until_arrival_upper_95ci",
            "effective_consumption_upper_95ci",
            "coverage_ratio",
            "consumption_data_quality_score",
            "consumption_confidence_level",
            "has_sufficient_consumption_data",
        ]
        assert list(result.columns) == expected_columns
        assert result["coverage_adequate"].dtype == pl.Boolean
        assert result["coverage_marginal"].dtype == pl.Boolean


@pytest.mark.integration
class TestPOCoverageAdequacyIntegration:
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
            receipts_df = load_raw_data("part_receipts")
        except FileNotFoundError:
            pytest.skip("Raw data files not found, skipping integration test")
        
        if qoh_df.is_empty() or sales_df.is_empty():
            pytest.skip("Raw data files are empty, skipping integration test")
        
        # Calculate dependencies
        consumption_df = calculate_consumption_per_part_location(sales_df)
        time_to_stockout_df = calculate_time_to_stockout(qoh_df, consumption_df)
        
        result = calculate_po_coverage_adequacy(
            time_to_stockout_df, backorders_df, receipts_df, consumption_df
        )
        
        # Verify we got some results
        assert len(result) > 0
        
        # Verify schema
        expected_columns = [
            "part_number",
            "location",
            "coverage_adequate",
            "coverage_marginal",
            "outstanding_po_quantity",
            "days_until_arrival",
            "consumption_until_arrival",
            "consumption_until_arrival_lower_95ci",
            "consumption_until_arrival_upper_95ci",
            "effective_consumption_upper_95ci",
            "coverage_ratio",
            "consumption_data_quality_score",
            "consumption_confidence_level",
            "has_sufficient_consumption_data",
        ]
        assert list(result.columns) == expected_columns

        # Verify coverage ratios are non-negative
        assert result["coverage_ratio"].min() >= 0
