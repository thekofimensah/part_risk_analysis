# Suggested Improvements

Consolidated list of possible enhancements from product discussions and prior design notes.

**Recently implemented**: (1) **Backorder severity → reorder_recommendation**: severity is now an input for prioritization (`reorder_priority = 0.6*urgency_score + 0.4*severity_score`). (2) **Supplier reliability in coverage uncertainties**: expected_arrival_coverage and po_coverage_adequacy use supplier reliability to widen `effective_consumption_upper_95ci` when suppliers are unreliable.

---

## 1. Gap penalty (data quality score)

**Current behaviour**: Only the gap between the *last two* observations is used; if that gap is >90 days a penalty (up to 15 points) is applied.

**Possible improvements**:

- **All-gaps penalty**: Compute every inter-observation gap (e.g. between month i and i+1). For each gap, apply a penalty that increases with gap size (e.g. linear or decay). Aggregate into a single score component (e.g. sum of penalties, max penalty, or sum weighted by recency so recent gaps count more). Then subtract from the data quality score.
- **Decay-weighted gaps**: Same as above but weight each gap’s penalty by recency (e.g. gaps near “today” matter more). Requires defining recency weights (e.g. exponential decay by end date of gap).
- **Feed gaps into weighted mean**: Instead of only quality score, use gap information when building the recency weights for the consumption estimate (e.g. down-weight or split weight across months that are far apart). Would require changing how `exponential_decay_weights` is applied (e.g. time-based instead of observation-index-based).

**Open choice**: One scalar penalty from all gaps (simpler) vs integrating gap info into the same decay framework used for the weighted mean (more coherent, more complex).

---

## 2. Consumption / trend / seasonality

- **Trend**: Already partially addressed by merging consumption_velocity into consumption (trend, slope, demand_shift). Optional: use trend to nudge point estimate or widen CIs (e.g. "increasing" → slightly higher central or wider upper_ci).
- **Seasonality**: If ≥24 months, optional seasonal factors or “no_seasonality” flag.
- **Regime flags**: demand_shift already in consumption; use in urgency and reorder logic where relevant.

---

## 3. Backorder severity ↔ location priority (alternative direction)

**Current**: Priority is used as input to severity (same dollar amount weighted by location priority). **Implemented**: Severity is now an input to **reorder_recommendation** for prioritization (reorder_priority combines urgency and severity_score).

**Alternative**: Use severity as input to priority — e.g. “locations with high backorder severity get higher priority.” Documented as an alternative in backorder_impact_severity and location_priority docstrings for future consideration.

---

## 4. Nonlinearity and thresholds

- **Time-to-stockout**: Optional “risk band” or stockout probability by day (bootstrap or consumption distribution); currently we use lower/upper CIs.
- **Reorder/PO coverage**: Critical/elevated bands and coverage_marginal already implemented; optional piecewise or sigmoid urgency in days_to_stockout.
- **Coverage ratio**: coverage_marginal for [0.95, 1.05] already implemented.

---

## 5. Data quality and production

- **Part receipts Location**: Document limitation; consider enriching from other sources or requesting Location in index.
- **Join validation**: After joins, validate row counts and log matched/unmatched; add tests for expected join behaviour.
- **Schema validation**: Validate required columns at asset boundaries; optional Pydantic models for outputs.
- **Parsing metrics**: Log parsing success/failure for text fields (dollar amounts, etc.); track rates.

---

## 6. Other scattered ideas

- **Bootstrap CIs**: For non-normal consumption, optional bootstrap in addition to weighted variance CIs.
- **Troubleshooting**: Add to main README or ops doc.
- **Magic numbers**: Centralise thresholds (e.g. 10% trend, 0.95–1.05 marginal band, 7/30 days urgency) in config or constants.

---

