"""Show sample data from reorder_recommendation dimension.

All calculations are per part per location (location-specific).
Uses optional po_coverage_adequacy, expected_arrival_coverage, and backorder_impact_severity
when raw data is available so that covered part-locations do not get recommend_reorder,
needs_attention is set for marginal coverage, and reorder_priority combines urgency and severity.
Backorder dollar amount (backorder_dollar_value) is propagated from backorder_impact_severity when available.
"""

import sys
from pathlib import Path

# Add project root to path
project_root = Path(__file__).parent.parent
sys.path.insert(0, str(project_root))

import polars as pl

from src.dimensions.backorder_impact_severity import calculate_backorder_impact_severity
from src.dimensions.consumption import calculate_consumption_per_part_location
from src.dimensions.expected_arrival_coverage import calculate_expected_arrival_coverage
from src.dimensions.location_priority import calculate_location_priority
from src.dimensions.parts_out_of_stock import calculate_parts_out_of_stock
from src.dimensions.po_coverage_adequacy import calculate_po_coverage_adequacy
from src.dimensions.reorder_recommendation import calculate_reorder_recommendation
from src.dimensions.time_to_stockout import calculate_time_to_stockout
from src.exploration import load_raw_data


def main():
    """Load data and show reorder_recommendation dimension sample."""
    pl.Config.set_tbl_cols(-1)  # Show all columns, no "..." truncation
    print("Loading qoh_history data...")
    try:
        qoh_df = load_raw_data("qoh_history")
        print(f"✓ Loaded {len(qoh_df):,} records from qoh_history")
    except FileNotFoundError as e:
        print(f"✗ Error: {e}")
        print("\nPlease materialize raw_qoh_history first:")
        print("  dagster asset materialize -f src/definitions.py --select raw_qoh_history")
        return 1

    print("\nLoading sales_history data...")
    try:
        sales_df = load_raw_data("sales_history")
        print(f"✓ Loaded {len(sales_df):,} records from sales_history")
    except FileNotFoundError as e:
        print(f"✗ Error: {e}")
        print("\nPlease materialize raw_sales_history first:")
        print("  dagster asset materialize -f src/definitions.py --select raw_sales_history")
        return 1

    print("\nLoading part_receipts data...")
    try:
        part_receipts_df = load_raw_data("part_receipts")
        print(f"✓ Loaded {len(part_receipts_df):,} records from part_receipts")
    except FileNotFoundError as e:
        print(f"✗ Error: {e}")
        print("\nPlease materialize raw_part_receipts first:")
        print("  dagster asset materialize -f src/definitions.py --select raw_part_receipts")
        return 1

    print("\nCalculating consumption dimension...")
    consumption_df = calculate_consumption_per_part_location(sales_df)
    print(f"✓ Calculated consumption for {len(consumption_df):,} part-location combinations")
    if "has_sufficient_data" in consumption_df.columns:
        sufficient_consumption = consumption_df.filter(pl.col("has_sufficient_data") == True).height
        print(f"  - {sufficient_consumption:,} part-locations with sufficient consumption data (≥3 months)")

    print("\nCalculating time_to_stockout dimension...")
    time_to_stockout_df = calculate_time_to_stockout(qoh_df, consumption_df)
    print(f"✓ Calculated time to stockout for {len(time_to_stockout_df):,} part-location combinations")

    po_coverage_df = None
    expected_arrival_df = None
    backorder_severity_df = None
    try:
        backorders_df = load_raw_data("sales_backorders")
        parts_out_of_stock_df = calculate_parts_out_of_stock(qoh_df)
        location_priority_df = calculate_location_priority(backorders_df, parts_out_of_stock_df)
        backorder_severity_df = calculate_backorder_impact_severity(backorders_df, location_priority_df)
        expected_arrival_df = calculate_expected_arrival_coverage(
            time_to_stockout_df, backorders_df, consumption_df
        )
        po_coverage_df = calculate_po_coverage_adequacy(
            time_to_stockout_df, backorders_df, part_receipts_df, consumption_df
        )
        print("✓ Computed po_coverage_adequacy, expected_arrival_coverage, backorder_impact_severity (for full pipeline)")
    except FileNotFoundError:
        print("⚠ sales_backorders not found; reorder_recommendation computed without coverage/severity (no needs_attention, reorder_priority)")

    print("\nCalculating reorder_recommendation dimension...")
    result = calculate_reorder_recommendation(
        time_to_stockout_df,
        part_receipts_df,
        po_coverage_adequacy_df=po_coverage_df,
        expected_arrival_coverage_df=expected_arrival_df,
        backorder_severity_df=backorder_severity_df,
    )
    print(f"✓ Calculated reorder recommendations for {len(result):,} part-location combinations")
    
    print("\n" + "=" * 100)
    print("SAMPLE DATA - reorder_recommendation")
    print("=" * 100)
    
    # Show first 10 rows with recommendations (if available)
    print("\nFirst 10 rows (with reorder recommendations):")
    # Use ~2x default width so the table doesn't wrap as much
    pl.Config.set_tbl_width_chars(200)
    recommended_rows = result.filter(pl.col("recommend_reorder") == True)
    if len(recommended_rows) > 0:
        print(recommended_rows.head(10))
    else:
        # Fallback to rows with sufficient data
        sufficient_data = result.filter(
            (pl.col("has_sufficient_consumption_data") == True) &
            (pl.col("days_to_stockout").is_not_null())
        )
        if len(sufficient_data) > 0:
            print(sufficient_data.head(10))
        else:
            print(result.head(10))
    pl.Config.set_tbl_width_chars(100)  # Restore default width for rest of output
    
    # Show summary statistics
    print("\n" + "=" * 100)
    print("SUMMARY STATISTICS")
    print("=" * 100)
    print(f"\nTotal part-location combinations: {len(result):,}")
    
    # Count recommendations
    recommended = result.filter(result["recommend_reorder"])
    not_recommended = result.filter(~result["recommend_reorder"])
    needs_attention = result.filter(result["needs_attention"]) if "needs_attention" in result.columns else pl.DataFrame()

    print(f"\nReorder recommendations:")
    print(f"  Recommended: {len(recommended):,} ({len(recommended)/len(result)*100:.1f}%)")
    print(f"  Not recommended: {len(not_recommended):,} ({len(not_recommended)/len(result)*100:.1f}%)")
    if "needs_attention" in result.columns and len(needs_attention) > 0:
        print(f"  Needs attention (marginal coverage): {len(needs_attention):,}")

    if len(recommended) > 0:
        print(f"\nUrgency score statistics (for recommended items):")
        print(f"  Mean: {recommended['urgency_score'].mean():.2f}")
        print(f"  Median: {recommended['urgency_score'].median():.2f}")
        print(f"  Min: {recommended['urgency_score'].min():.2f}")
        print(f"  Max: {recommended['urgency_score'].max():.2f}")
        if "severity_score" in result.columns and recommended["severity_score"].null_count() < len(recommended):
            print(f"\nSeverity score (for recommended items):")
            print(f"  Mean: {recommended['severity_score'].mean():.2f}")
            print(f"  Max: {recommended['severity_score'].max():.2f}")
        if "reorder_priority" in result.columns and recommended["reorder_priority"].null_count() < len(recommended):
            print(f"\nReorder priority (0.6*urgency + 0.4*severity):")
            print(f"  Mean: {recommended['reorder_priority'].mean():.2f}")
            print(f"  Max: {recommended['reorder_priority'].max():.2f}")
        if "backorder_dollar_value" in result.columns:
            with_dollar = recommended.filter(pl.col("backorder_dollar_value") > 0)
            if len(with_dollar) > 0:
                print(f"\nBackorder dollar value (for recommended items with backorders):")
                print(f"  Sum: ${with_dollar['backorder_dollar_value'].sum():,.2f}")
                print(f"  Mean: ${with_dollar['backorder_dollar_value'].mean():,.2f}")
                print(f"  Max: ${with_dollar['backorder_dollar_value'].max():,.2f}")
        
        print(f"\nTime to stockout statistics (for recommended items):")
        valid_tts = recommended.filter(recommended["days_to_stockout"].is_not_null())
        if len(valid_tts) > 0:
            print(f"  Mean: {valid_tts['days_to_stockout'].mean():.2f} days")
            print(f"  Median: {valid_tts['days_to_stockout'].median():.2f} days")
            print(f"  Min: {valid_tts['days_to_stockout'].min():.2f} days")
            print(f"  Max: {valid_tts['days_to_stockout'].max():.2f} days")
        
        print(f"\nLead time statistics (for recommended items):")
        valid_lt = recommended.filter(recommended["part_lead_time"].is_not_null() & (recommended["part_lead_time"] > 0))
        if len(valid_lt) > 0:
            print(f"  Mean: {valid_lt['part_lead_time'].mean():.2f} days")
            print(f"  Median: {valid_lt['part_lead_time'].median():.2f} days")
            print(f"  Min: {valid_lt['part_lead_time'].min():.2f} days")
            print(f"  Max: {valid_lt['part_lead_time'].max():.2f} days")
    
    # Show top 10 most urgent recommendations (by reorder_priority when available, else urgency_score)
    if len(recommended) > 0:
        print("\n" + "=" * 100)
        print("TOP 10 REORDER RECOMMENDATIONS (by reorder_priority or urgency_score)")
        print("=" * 100)
        sort_col = "reorder_priority" if "reorder_priority" in recommended.columns and recommended["reorder_priority"].null_count() < len(recommended) else "urgency_score"
        top_10_urgent = recommended.sort(sort_col, descending=True).head(10)
        for row in top_10_urgent.iter_rows(named=True):
            tts = row.get("days_to_stockout", 0) or 0
            lt = row.get("part_lead_time", 0) or 0
            excess = lt - tts if tts > 0 and lt > 0 else 0
            priority_str = f", priority: {row.get('reorder_priority') or 0:6.2f}" if row.get("reorder_priority") is not None else ""
            dollar_str = f", backorder $: {row.get('backorder_dollar_value') or 0:,.2f}" if row.get("backorder_dollar_value") is not None and (row.get("backorder_dollar_value") or 0) > 0 else ""
            print(
                f"  {row['part_number']:15s} @ {row['location']:5s}: "
                f"urgency: {row['urgency_score']:6.2f}{priority_str}{dollar_str}, "
                f"stockout in: {tts:6.2f} days, "
                f"lead time: {lt:6.2f} days, "
                f"excess: {excess:6.2f} days"
            )
    
    # Show schema
    print("\n" + "=" * 100)
    print("SCHEMA")
    print("=" * 100)
    print(result.schema)
    
    return 0


if __name__ == "__main__":
    sys.exit(main())
