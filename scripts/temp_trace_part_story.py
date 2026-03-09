"""
Temporary script: trace a few part-locations through all dimensions and verify
the "story" (raw data → consumption → time_to_stockout → ... → reorder) is consistent.

Usage:
  python scripts/temp_trace_part_story.py              # trace 3 part-locations from backorders
  python scripts/temp_trace_part_story.py --top10-reorder   # trace same top 10 as show_reorder_recommendation

Checks: raw sales_history sum vs consumption total_quantity; time_to_stockout vs qty/consumption;
coverage and reorder logic. Can be removed after validation or kept for future spot-checks.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

project_root = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(project_root))

from datetime import datetime, timedelta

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


def main() -> int:
    parser = argparse.ArgumentParser(description="Trace part-locations through dimensions.")
    parser.add_argument(
        "--top10-reorder",
        action="store_true",
        help="Use top 10 from reorder_recommendation (recommend_reorder=True, sort by reorder_priority desc), same as show_reorder_recommendation script.",
    )
    args = parser.parse_args()

    pl.Config.set_tbl_cols(-1)
    pl.Config.set_tbl_width_chars(180)

    # Load raw data
    try:
        sales_df = load_raw_data("sales_history")
        qoh_df = load_raw_data("qoh_history")
        backorders_df = load_raw_data("sales_backorders")
        receipts_df = load_raw_data("part_receipts")
    except FileNotFoundError as e:
        print(f"Cannot load raw data: {e}")
        return 1

    # Pick part-locations that have backorders so we have a rich story
    if "PartNumber" in backorders_df.columns and "Location" in backorders_df.columns:
        backorder_pl = (
            backorders_df.select(["PartNumber", "Location"])
            .unique()
            .head(20)
        )
    else:
        print("Backorders missing PartNumber/Location")
        return 1

    # Filter to those that also have consumption and qoh so we can trace fully
    consumption_df = calculate_consumption_per_part_location(sales_df)
    parts_out_of_stock_df = calculate_parts_out_of_stock(qoh_df)
    location_priority_df = calculate_location_priority(backorders_df, parts_out_of_stock_df)
    severity_df = calculate_backorder_impact_severity(backorders_df, location_priority_df)
    time_to_stockout_df = calculate_time_to_stockout(qoh_df, consumption_df)
    expected_arrival_df = calculate_expected_arrival_coverage(
        time_to_stockout_df, backorders_df, consumption_df
    )
    po_coverage_df = calculate_po_coverage_adequacy(
        time_to_stockout_df, backorders_df, receipts_df, consumption_df
    )
    reorder_df = calculate_reorder_recommendation(
        time_to_stockout_df,
        receipts_df,
        po_coverage_adequacy_df=po_coverage_df,
        expected_arrival_coverage_df=expected_arrival_df,
        backorder_severity_df=severity_df,
    )

    # Pick part-locations to trace
    examples: list[tuple[str, str]] = []
    if args.top10_reorder:
        recommended = reorder_df.filter(pl.col("recommend_reorder") == True)
        if "reorder_priority" in recommended.columns:
            top10 = recommended.sort("reorder_priority", descending=True).head(10)
        else:
            top10 = recommended.sort("urgency_score", descending=True).head(10)
        for row in top10.iter_rows(named=True):
            examples.append((row["part_number"], row["location"]))
        print(f"Using top {len(examples)} reorder recommendations (same as show_reorder_recommendation script).")
    else:
        # Pick 3 part-locations from backorders that appear in consumption and time_to_stockout
        for row in backorder_pl.iter_rows(named=True):
            p, loc = row["PartNumber"], row["Location"]
            if (
                consumption_df.filter(
                    (pl.col("part_number") == p) & (pl.col("location") == loc)
                ).height
                > 0
                and time_to_stockout_df.filter(
                    (pl.col("part_number") == p) & (pl.col("location") == loc)
                ).height
                > 0
            ):
                examples.append((p, loc))
                if len(examples) >= 3:
                    break

        if not examples:
            print("No part-locations found that have both consumption and time_to_stockout. Using first 2 from backorders.")
            for row in backorder_pl.head(2).iter_rows(named=True):
                examples.append((row["PartNumber"], row["Location"]))

    for part_number, location in examples:
        print("\n" + "=" * 100)
        print(f"TRACE: part_number={part_number!r} location={location!r}")
        print("=" * 100)

        # 1) Raw sales_history (Type=All, positive Quantity)
        sh = sales_df.filter(
            (pl.col("PartNumber") == part_number) & (pl.col("Location") == location)
        )
        if "Type" in sh.columns:
            sh = sh.filter(pl.col("Type") == "All")
        sh = sh.filter(pl.col("Quantity") > 0)
        if len(sh) > 0:
            total_qty_raw = sh["Quantity"].sum()
            dates = sh["Date"].to_list()
            first_date = min(dates)
            today = datetime.now().strftime("%Y-%m-%d")
            first_d = datetime.strptime(str(first_date)[:10], "%Y-%m-%d").date()
            today_d = datetime.strptime(today, "%Y-%m-%d").date()
            total_days = (today_d - first_d).days + 1
            print("\n1) RAW sales_history (Type=All, Qty>0):")
            print(f"   Rows: {len(sh)}, total Quantity: {total_qty_raw}, first_date: {first_date}, total_days (first→today): {total_days}")
            print(f"   Naive avg daily = total_quantity/total_days = {total_qty_raw}/{total_days} = {total_qty_raw/total_days:.6f}")
        else:
            print("\n1) RAW sales_history: no rows for this part-location (Type=All, Qty>0)")

        # 2) Consumption
        c = consumption_df.filter(
            (pl.col("part_number") == part_number) & (pl.col("location") == location)
        )
        if len(c) == 1:
            r = c.to_dicts()[0]
            print("\n2) CONSUMPTION:")
            print(f"   total_quantity={r['total_quantity']}, total_days={r['total_days']}, avg_daily_consumption={r['avg_daily_consumption']:.6f}, avg_daily_consumption_no_decay={r.get('avg_daily_consumption_no_decay', 'N/A')}")
            if len(sh) > 0:
                if r["total_quantity"] != total_qty_raw:
                    print(f"   WARN: consumption total_quantity {r['total_quantity']} != raw sum {total_qty_raw}")
                if abs(r["avg_daily_consumption_no_decay"] - total_qty_raw / total_days) > 1e-3:
                    print(f"   WARN: no_decay {r['avg_daily_consumption_no_decay']:.6f} != {total_qty_raw/total_days:.6f}")
        else:
            print("\n2) CONSUMPTION: no row")

        # 3) QOH / parts_out_of_stock
        # QOH: we need to get inventory for this part-location from qoh_df (LocationDetails)
        try:
            if "LocationDetails" in qoh_df.columns:
                flat = qoh_df.explode("LocationDetails")
                inv = flat.filter(
                    (pl.col("PartNumber") == part_number)
                    & (pl.col("LocationDetails").struct.field("Location") == location)
                )
                if len(inv) > 0:
                    # Latest snapshot
                    if "DateTimeUpdated" in inv.columns:
                        inv = inv.sort("DateTimeUpdated", descending=True).head(1)
                    qav_ser = inv["LocationDetails"].struct.field("QuantityAvailable")
                    qav = int(qav_ser[0]) if len(qav_ser) > 0 else None
                    struct_f = inv["LocationDetails"].struct.fields
                    tav = None
                    if "TotalAvailability" in struct_f:
                        tav_ser = inv["LocationDetails"].struct.field("TotalAvailability")
                        tav = int(tav_ser[0]) if len(tav_ser) > 0 else None
                    print("\n3) QOH (latest snapshot):")
                    print(f"   quantity_available={qav}, total_availability={tav}")
                else:
                    print("\n3) QOH: no row for this part-location")
            else:
                print("\n3) QOH: no LocationDetails column")
        except Exception as e:
            print(f"\n3) QOH error: {e}")

        pos = parts_out_of_stock_df.filter(
            (pl.col("part_number") == part_number) & (pl.col("location") == location)
        )
        print(f"   parts_out_of_stock: {'YES' if len(pos) > 0 else 'NO'}")

        # 4) Time to stockout
        tts = time_to_stockout_df.filter(
            (pl.col("part_number") == part_number) & (pl.col("location") == location)
        )
        if len(tts) == 1:
            r = tts.to_dicts()[0]
            qty = r.get("quantity_available") or r.get("total_availability") or 0
            cons = r.get("avg_daily_consumption") or 0
            days = r.get("days_to_stockout")
            print("\n4) TIME_TO_STOCKOUT:")
            print(f"   quantity_available={qty}, avg_daily_consumption={cons}, days_to_stockout={days}")
            if cons and cons > 0 and days is not None and qty is not None:
                expected_days = qty / cons
                if abs(days - expected_days) > 1.0:
                    print(f"   WARN: days_to_stockout {days} vs expected qty/consumption {expected_days:.2f}")
        else:
            print("\n4) TIME_TO_STOCKOUT: no row")

        # 5) Location priority
        lp = location_priority_df.filter(
            (pl.col("part_number") == part_number) & (pl.col("location") == location)
        )
        if len(lp) == 1:
            r = lp.to_dicts()[0]
            print("\n5) LOCATION_PRIORITY:")
            print(f"   priority_score={r.get('priority_score')}, backorder_dollar_value={r.get('backorder_dollar_value')}, quantity_backordered={r.get('quantity_backordered')}, is_out_of_stock={r.get('is_out_of_stock')}")
        else:
            print("\n5) LOCATION_PRIORITY: no row")

        # 6) Backorder severity
        sev = severity_df.filter(
            (pl.col("part_number") == part_number) & (pl.col("location") == location)
        )
        if len(sev) == 1:
            r = sev.to_dicts()[0]
            print("\n6) BACKORDER_IMPACT_SEVERITY:")
            print(f"   severity_score={r.get('severity_score')}, backorder_dollar_value={r.get('backorder_dollar_value')}, fill_rate={r.get('fill_rate')}, customer_type={r.get('customer_type')}")
        else:
            print("\n6) BACKORDER_IMPACT_SEVERITY: no row")

        # 7) Expected arrival coverage
        eac = expected_arrival_df.filter(
            (pl.col("part_number") == part_number) & (pl.col("location") == location)
        )
        if len(eac) == 1:
            r = eac.to_dicts()[0]
            print("\n7) EXPECTED_ARRIVAL_COVERAGE:")
            print(f"   will_cover_demand={r.get('will_cover_demand')}, coverage_ratio={r.get('coverage_ratio')}, arrival_quantity={r.get('arrival_quantity')}, days_until_arrival={r.get('days_until_arrival')}, consumption_until_arrival={r.get('consumption_until_arrival')}")
        else:
            print("\n7) EXPECTED_ARRIVAL_COVERAGE: no row")

        # 8) PO coverage adequacy
        po = po_coverage_df.filter(
            (pl.col("part_number") == part_number) & (pl.col("location") == location)
        )
        if len(po) == 1:
            r = po.to_dicts()[0]
            print("\n8) PO_COVERAGE_ADEQUACY:")
            print(f"   coverage_adequate={r.get('coverage_adequate')}, coverage_marginal={r.get('coverage_marginal')}, coverage_ratio={r.get('coverage_ratio')}, outstanding_po_quantity={r.get('outstanding_po_quantity')}, consumption_until_arrival={r.get('consumption_until_arrival')}")
        else:
            print("\n8) PO_COVERAGE_ADEQUACY: no row")

        # 9) Reorder recommendation
        rr = reorder_df.filter(
            (pl.col("part_number") == part_number) & (pl.col("location") == location)
        )
        if len(rr) == 1:
            r = rr.to_dicts()[0]
            print("\n9) REORDER_RECOMMENDATION:")
            print(f"   recommend_reorder={r.get('recommend_reorder')}, needs_attention={r.get('needs_attention')}, urgency_score={r.get('urgency_score')}, severity_score={r.get('severity_score')}, reorder_priority={r.get('reorder_priority')}, days_to_stockout={r.get('days_to_stockout')}, part_lead_time={r.get('part_lead_time')}")
        else:
            print("\n9) REORDER_RECOMMENDATION: no row")

    print("\n" + "=" * 100)
    print("Trace done. Check for WARN lines and that column names/values match expectations.")
    if args.top10_reorder and examples:
        print("\n--- ASSESSMENT (top 10 reorder) ---")
        print("For each part above, verify: (1) recommend_reorder=True; (2) part_lead_time > days_to_stockout;")
        print("(3) coverage_adequate and will_cover_demand are False (otherwise reorder would be suppressed);")
        print("(4) consumption total_quantity matches raw sales_history sum; (5) days_to_stockout ≈ quantity_available / avg_daily_consumption.")
    print("=" * 100)
    return 0


if __name__ == "__main__":
    sys.exit(main())
