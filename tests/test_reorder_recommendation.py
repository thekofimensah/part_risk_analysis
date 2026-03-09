"""Pytest tests for reorder recommendation dimension calculation.

Tests cover:
- Reorder recommendation when PartLeadTime > time_to_stockout
- Edge cases (no lead time, already out of stock, no consumption)
- Urgency score calculation
- Integration with real data samples
"""

import pytest

import polars as pl

from src.dimensions.reorder_recommendation import calculate_reorder_recommendation


def create_time_to_stockout_df(
    part_numbers: list[str],
    locations: list[str],
    days_to_stockout: list[float | None],
    is_out_of_stock: list[bool],
    lower_ci: list[float | None] | None = None,
    upper_ci: list[float | None] | None = None,
    data_quality_score: list[float] | None = None,
    confidence_level: list[str] | None = None,
    has_sufficient_data: list[bool] | None = None,
    avg_daily_consumption: list[float] | None = None,
    consumption_last_date: list[str] | None = None,
) -> pl.DataFrame:
    """Helper to create time_to_stockout DataFrame with sophisticated columns."""
    n = len(part_numbers)
    if lower_ci is None:
        lower_ci = [dts * 0.9 if dts is not None else None for dts in days_to_stockout]
    if upper_ci is None:
        upper_ci = [dts * 1.1 if dts is not None else None for dts in days_to_stockout]
    if data_quality_score is None:
        data_quality_score = [75.0] * n
    if confidence_level is None:
        confidence_level = ["high"] * n
    if has_sufficient_data is None:
        has_sufficient_data = [True] * n
    if avg_daily_consumption is None:
        avg_daily_consumption = [1.0] * n
    if consumption_last_date is None:
        consumption_last_date = ["2025-01-31"] * n

    total_availability = [100] * n
    quantity_available = [100] * n  # same as total_availability for tests

    return pl.DataFrame({
        "part_number": part_numbers,
        "location": locations,
        "quantity_available": quantity_available,
        "total_availability": total_availability,
        "days_to_stockout": days_to_stockout,
        "days_to_stockout_lower_95ci": lower_ci,
        "days_to_stockout_upper_95ci": upper_ci,
        "is_out_of_stock": is_out_of_stock,
        "has_consumption_data": [dts is not None for dts in days_to_stockout],
        "consumption_std_error": [0.1] * n,
        "consumption_data_quality_score": data_quality_score,
        "consumption_confidence_level": confidence_level,
        "has_sufficient_consumption_data": has_sufficient_data,
        "avg_daily_consumption": avg_daily_consumption,
        "consumption_last_date": consumption_last_date,
    })


class TestReorderRecommendationBasic:
    """Tests for basic reorder recommendation calculation."""

    def test_recommend_reorder_when_lead_time_exceeds_stockout(self):
        """Test that reorder is recommended when lead time > time to stockout."""
        time_to_stockout_df = create_time_to_stockout_df(
            ["PART1"], ["LOC1"], [10.0], [False]  # Will run out in 10 days
        )
        
        part_receipts_df = pl.DataFrame({
            "PartNumber": ["PART1"],
            "Location": ["LOC1"],
            "PartLeadTime": ["15"],  # Lead time is 15 days > 10 days
        })
        
        result = calculate_reorder_recommendation(time_to_stockout_df, part_receipts_df)
        
        assert len(result) == 1
        assert result["recommend_reorder"][0] is True
        assert result["days_to_stockout"][0] == 10.0
        assert result["part_lead_time"][0] == 15.0
        assert result["urgency_score"][0] > 0

    def test_no_reorder_when_lead_time_less_than_stockout(self):
        """Test that reorder is not recommended when lead time < time to stockout."""
        time_to_stockout_df = create_time_to_stockout_df(
            ["PART1"], ["LOC1"], [30.0], [False]  # Will run out in 30 days
        )
        
        part_receipts_df = pl.DataFrame({
            "PartNumber": ["PART1"],
            "Location": ["LOC1"],
            "PartLeadTime": ["15"],  # Lead time is 15 days < 30 days
        })
        
        result = calculate_reorder_recommendation(time_to_stockout_df, part_receipts_df)
        
        assert len(result) == 1
        assert result["recommend_reorder"][0] is False
        assert result["urgency_score"][0] == 0.0

    def test_no_reorder_when_already_out_of_stock(self):
        """Test that reorder is not recommended when already out of stock."""
        time_to_stockout_df = create_time_to_stockout_df(
            ["PART1"], ["LOC1"], [0.0], [True]  # Already out of stock
        )
        
        part_receipts_df = pl.DataFrame({
            "PartNumber": ["PART1"],
            "Location": ["LOC1"],
            "PartLeadTime": ["15"],
        })
        
        result = calculate_reorder_recommendation(time_to_stockout_df, part_receipts_df)
        
        assert len(result) == 1
        assert result["recommend_reorder"][0] is False

    def test_no_reorder_when_no_consumption_data(self):
        """Test that reorder is not recommended when no consumption data."""
        time_to_stockout_df = create_time_to_stockout_df(
            ["PART1"], ["LOC1"], [None], [False],  # No consumption data
            lower_ci=[None],
            upper_ci=[None],
            data_quality_score=[0.0],
            confidence_level=["insufficient"],
            has_sufficient_data=[False],
        )
        
        part_receipts_df = pl.DataFrame({
            "PartNumber": ["PART1"],
            "Location": ["LOC1"],
            "PartLeadTime": ["15"],
        })
        
        result = calculate_reorder_recommendation(time_to_stockout_df, part_receipts_df)
        
        assert len(result) == 1
        assert result["recommend_reorder"][0] is False

    def test_urgency_score_calculation(self):
        """Test that urgency score increases with excess lead time."""
        time_to_stockout_df = create_time_to_stockout_df(
            ["PART1", "PART2"], ["LOC1", "LOC1"], [5.0, 10.0], [False, False]  # Different times to stockout
        )
        
        part_receipts_df = pl.DataFrame({
            "PartNumber": ["PART1", "PART2"],
            "Location": ["LOC1", "LOC1"],
            "PartLeadTime": ["20", "20"],  # Same lead time
        })
        
        result = calculate_reorder_recommendation(time_to_stockout_df, part_receipts_df)
        
        assert len(result) == 2
        # PART1 has less time to stockout, should have higher urgency
        part1 = result.filter(pl.col("part_number") == "PART1")
        part2 = result.filter(pl.col("part_number") == "PART2")
        assert part1["recommend_reorder"][0] is True
        assert part2["recommend_reorder"][0] is True
        assert part1["urgency_score"][0] > part2["urgency_score"][0]

    def test_parsing_lead_time_from_string(self):
        """Test parsing of lead time stored as string."""
        time_to_stockout_df = create_time_to_stockout_df(
            ["PART1"], ["LOC1"], [10.0], [False]
        )
        
        part_receipts_df = pl.DataFrame({
            "PartNumber": ["PART1"],
            "Location": ["LOC1"],
            "PartLeadTime": [" 25 "],  # String with spaces
        })
        
        result = calculate_reorder_recommendation(time_to_stockout_df, part_receipts_df)
        
        assert len(result) == 1
        assert result["part_lead_time"][0] == 25.0

    def test_empty_dataframe(self):
        """Test handling of empty DataFrame."""
        time_to_stockout_df = create_time_to_stockout_df([], [], [], [])
        
        part_receipts_df = pl.DataFrame({
            "PartNumber": [],
            "Location": [],
            "PartLeadTime": [],
        })
        
        result = calculate_reorder_recommendation(time_to_stockout_df, part_receipts_df)
        
        assert len(result) == 0
        assert result.schema["part_number"] == pl.Utf8

    def test_output_schema(self):
        """Test that output has correct schema (why_reorder, urgency_band, etc.)."""
        time_to_stockout_df = create_time_to_stockout_df(
            ["PART1"], ["LOC1"], [10.0], [False]
        )
        
        part_receipts_df = pl.DataFrame({
            "PartNumber": ["PART1"],
            "Location": ["LOC1"],
            "PartLeadTime": ["15"],
        })
        
        result = calculate_reorder_recommendation(time_to_stockout_df, part_receipts_df)
        
        expected_columns = [
            "part_number",
            "location",
            "recommend_reorder",
            "why_reorder",
            "needs_attention",
            "urgency_band",
            "urgency_score",
            "severity_score",
            "reorder_priority",
            "backorder_dollar_value",
            "quantity_available",
            "total_availability",
            "days_to_stockout",
            "days_until_stockout",
            "days_to_stockout_lower_95ci",
            "days_to_stockout_upper_95ci",
            "part_lead_time",
            "gap_days_lead_minus_stockout",
            "consumption_units_per_day",
            "last_available_consumption_date",
            "consumption_data_quality_score",
            "consumption_confidence_level",
            "has_sufficient_consumption_data",
        ]
        assert list(result.columns) == expected_columns
        assert result["recommend_reorder"].dtype == pl.Boolean
        assert result["total_availability"][0] == 100
        assert "why_reorder" in result.columns
        assert result["urgency_band"][0] in ("critical", "elevated", "normal", "")
        assert result["consumption_units_per_day"][0] == 1.0
        assert result["last_available_consumption_date"][0] == "2025-01-31"
        assert result["urgency_score"].dtype == pl.Float64
        assert result["urgency_score"].min() >= 0
        assert result["urgency_score"].max() <= 100

    def test_needs_attention_false_without_coverage(self):
        """Without po_coverage or expected_arrival, needs_attention is always False."""
        time_to_stockout_df = create_time_to_stockout_df(
            ["PART1"], ["LOC1"], [10.0], [False]
        )
        part_receipts_df = pl.DataFrame({
            "PartNumber": ["PART1"],
            "Location": ["LOC1"],
            "PartLeadTime": ["15"],
        })
        result = calculate_reorder_recommendation(time_to_stockout_df, part_receipts_df)
        assert "needs_attention" in result.columns
        assert result["needs_attention"].sum() == 0
        assert (result["needs_attention"] == False).all()

    def test_needs_attention_true_when_po_coverage_marginal(self):
        """When PO coverage is adequate but marginal, recommend_reorder=False and needs_attention=True."""
        time_to_stockout_df = create_time_to_stockout_df(
            ["PART1"], ["LOC1"], [10.0], [False]  # lead 15 > 10 → would recommend reorder
        )
        part_receipts_df = pl.DataFrame({
            "PartNumber": ["PART1"],
            "Location": ["LOC1"],
            "PartLeadTime": ["15"],
        })
        po_coverage_df = pl.DataFrame({
            "part_number": ["PART1"],
            "location": ["LOC1"],
            "coverage_adequate": [True],
            "coverage_marginal": [True],
        })
        result = calculate_reorder_recommendation(
            time_to_stockout_df,
            part_receipts_df,
            po_coverage_adequacy_df=po_coverage_df,
        )
        assert len(result) == 1
        assert result["recommend_reorder"][0] is False
        assert result["needs_attention"][0] is True

    def test_needs_attention_true_when_expected_arrival_marginal(self):
        """When expected arrival will_cover but marginal, needs_attention=True."""
        time_to_stockout_df = create_time_to_stockout_df(
            ["PART1"], ["LOC1"], [10.0], [False]
        )
        part_receipts_df = pl.DataFrame({
            "PartNumber": ["PART1"],
            "Location": ["LOC1"],
            "PartLeadTime": ["15"],
        })
        expected_arrival_df = pl.DataFrame({
            "part_number": ["PART1"],
            "location": ["LOC1"],
            "will_cover_demand": [True],
            "coverage_marginal": [True],
        })
        result = calculate_reorder_recommendation(
            time_to_stockout_df,
            part_receipts_df,
            expected_arrival_coverage_df=expected_arrival_df,
        )
        assert len(result) == 1
        assert result["recommend_reorder"][0] is False
        assert result["needs_attention"][0] is True

    def test_needs_attention_false_when_covered_but_not_marginal(self):
        """When covered and not marginal, needs_attention is False."""
        time_to_stockout_df = create_time_to_stockout_df(
            ["PART1"], ["LOC1"], [10.0], [False]
        )
        part_receipts_df = pl.DataFrame({
            "PartNumber": ["PART1"],
            "Location": ["LOC1"],
            "PartLeadTime": ["15"],
        })
        po_coverage_df = pl.DataFrame({
            "part_number": ["PART1"],
            "location": ["LOC1"],
            "coverage_adequate": [True],
            "coverage_marginal": [False],
        })
        result = calculate_reorder_recommendation(
            time_to_stockout_df,
            part_receipts_df,
            po_coverage_adequacy_df=po_coverage_df,
        )
        assert len(result) == 1
        assert result["recommend_reorder"][0] is False
        assert result["needs_attention"][0] is False

    def test_backorder_dollar_value_propagated_when_severity_provided(self):
        """When backorder_severity_df has backorder_dollar_value, it is propagated to output."""
        time_to_stockout_df = create_time_to_stockout_df(
            ["PART1"], ["LOC1"], [10.0], [False]
        )
        part_receipts_df = pl.DataFrame({
            "PartNumber": ["PART1"],
            "Location": ["LOC1"],
            "PartLeadTime": ["15"],
        })
        backorder_severity_df = pl.DataFrame({
            "part_number": ["PART1"],
            "location": ["LOC1"],
            "severity_score": [50.0],
            "backorder_dollar_value": [2500.0],
        })
        result = calculate_reorder_recommendation(
            time_to_stockout_df,
            part_receipts_df,
            backorder_severity_df=backorder_severity_df,
        )
        assert len(result) == 1
        assert result["backorder_dollar_value"][0] == 2500.0
        assert result["severity_score"][0] == 50.0

    def test_backorder_dollar_value_zero_when_severity_not_provided(self):
        """When backorder_severity_df is not provided, backorder_dollar_value is 0."""
        time_to_stockout_df = create_time_to_stockout_df(
            ["PART1"], ["LOC1"], [10.0], [False]
        )
        part_receipts_df = pl.DataFrame({
            "PartNumber": ["PART1"],
            "Location": ["LOC1"],
            "PartLeadTime": ["15"],
        })
        result = calculate_reorder_recommendation(time_to_stockout_df, part_receipts_df)
        assert len(result) == 1
        assert result["backorder_dollar_value"][0] == 0.0

    def test_needs_attention_requires_covered_and_marginal(self):
        """needs_attention is True only when both covered and any_marginal (e.g. not when marginal but not covered)."""
        time_to_stockout_df = create_time_to_stockout_df(
            ["PART1", "PART2"], ["LOC1", "LOC1"], [10.0, 10.0], [False, False]
        )
        part_receipts_df = pl.DataFrame({
            "PartNumber": ["PART1", "PART2"],
            "Location": ["LOC1", "LOC1"],
            "PartLeadTime": ["15", "15"],
        })
        # PART1: covered + marginal → needs_attention True
        # PART2: not covered (adequate=False) but marginal True → still recommend_reorder, needs_attention False
        po_coverage_df = pl.DataFrame({
            "part_number": ["PART1", "PART2"],
            "location": ["LOC1", "LOC1"],
            "coverage_adequate": [True, False],
            "coverage_marginal": [True, True],
        })
        result = calculate_reorder_recommendation(
            time_to_stockout_df,
            part_receipts_df,
            po_coverage_adequacy_df=po_coverage_df,
        )
        assert len(result) == 2
        part1 = result.filter(pl.col("part_number") == "PART1").to_dicts()[0]
        part2 = result.filter(pl.col("part_number") == "PART2").to_dicts()[0]
        assert part1["recommend_reorder"] is False and part1["needs_attention"] is True
        assert part2["recommend_reorder"] is True and part2["needs_attention"] is False


@pytest.mark.integration
class TestReorderRecommendationIntegration:
    """Integration tests with real data samples."""

    def test_with_real_data_files(self):
        """Test with real data structure (if files exist)."""
        try:
            from src.exploration import load_raw_data
            from src.dimensions.consumption import calculate_consumption_per_part_location
            from src.dimensions.time_to_stockout import calculate_time_to_stockout
            
            qoh_df = load_raw_data("qoh_history")
            sales_df = load_raw_data("sales_history")
            part_receipts_df = load_raw_data("part_receipts")
        except FileNotFoundError:
            pytest.skip("Raw data files not found, skipping integration test")
        
        if qoh_df.is_empty() or sales_df.is_empty():
            pytest.skip("Raw data files are empty, skipping integration test")
        
        # Calculate dependencies
        consumption_df = calculate_consumption_per_part_location(sales_df)
        time_to_stockout_df = calculate_time_to_stockout(qoh_df, consumption_df)
        
        result = calculate_reorder_recommendation(time_to_stockout_df, part_receipts_df)
        
        # Verify we got some results
        assert len(result) > 0
        
        # Verify schema
        assert "why_reorder" in result.columns
        assert "urgency_band" in result.columns
        assert "quantity_available" in result.columns
        assert "part_lead_time" in result.columns
        assert "days_to_stockout" in result.columns
        assert "backorder_dollar_value" in result.columns

        # Verify urgency scores are in valid range
        if len(result.filter(pl.col("recommend_reorder"))) > 0:
            recommended = result.filter(pl.col("recommend_reorder"))
            assert recommended["urgency_score"].min() >= 0
            assert recommended["urgency_score"].max() <= 100
