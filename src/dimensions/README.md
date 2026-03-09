# Dimensions

This directory contains dimension calculation modules for parts inventory management.

## Location-Specific Calculations

**All dimensions calculate metrics per part per location** (not just per part). This ensures that:
- Inventory levels are tracked separately for each location
- Consumption rates are location-specific
- Recommendations and alerts are location-aware
- Supplier performance can vary by location

### Location Handling

- **Dimensions with location data**: All calculations group by both `part_number` and `location`
- **Dimensions using part_receipts**: Since `part_receipts` may not have a `Location` column in downloaded data, these dimensions:
  - Join with location-specific dimensions (like `time_to_stockout`) to preserve location information
  - Use location from the joined dimension when available
  - Fall back to part-only calculations when location is truly unavailable (with appropriate warnings)

## Consumption Dimension

### Overview

Calculates **average daily consumption per part number per location** based on historical sales data.

## Output Schema

The dimension produces a DataFrame with the following columns:

- `part_number` (str): Part number identifier
- `location` (str): Location code where consumption occurred
- `total_quantity` (int64): Total quantity consumed across all months with data
- `total_days` (int64): **Total days from first_date to today** (inclusive) - the full period
- `avg_daily_consumption` (float64): **Average daily consumption** = total_quantity / total_days
- `avg_daily_consumption_lower_95ci` (float64): Lower bound of 95% confidence interval for daily consumption
- `avg_daily_consumption_upper_95ci` (float64): Upper bound of 95% confidence interval for daily consumption
- `consumption_std_error` (float64): Standard error of consumption estimate
- `num_months` (int64): Number of months with consumption data
- `first_date` (str): First date (month-end) with consumption
- `last_date` (str): Last date (month-end) with consumption
- `data_quality_score` (float64): Data quality score (0-100, higher = more reliable)
- `confidence_level` (str): Confidence level ("high" ≥12 months, "medium" 6-11, "low" 3-5, "low_precision" 1-2 months, "insufficient" 0)
- `has_sufficient_data` (bool): Boolean indicating if sufficient data exists (≥3 months)
- `avg_daily_consumption_no_decay` (float64): Full-period average without recency decay (total_quantity/total_days); reference only
- `used_borrow_strength` (bool): True when estimate used part/location priors for &lt;3 months (sparse data)

## Calculation Method

1. **Filter**: Only includes records with `Quantity > 0` (excludes zero and negative quantities)
2. **Aggregate by month**: For each PartNumber + Location + Date combination, sum quantities across all Types
3. **Aggregate by part-location**: Sum total quantities across all months with data
4. **Calculate total days**: Calculate days from `first_date` to today (inclusive) - this represents the full period, not just months with data
5. **Calculate average**: `avg_daily_consumption = total_quantity / total_days`

**Important**: The calculation uses the **full period from first_date to today**, not just the sum of days in months with data. This provides a true average daily consumption rate over the entire time period.

## Data Source

- **Index**: `sales_history`
- **Key Fields**:
  - `Date`: Month-end date (YYYY-MM-DD format)
  - `PartNumber`: Part identifier
  - `Location`: Location code
  - `Quantity`: Monthly consumption quantity
  - `Type`: Consumption type (Domestic, International, Kits, etc.)

## Usage

### As Python Function

```python
from src.dimensions.consumption import calculate_consumption_per_part_location
from src.exploration import load_raw_data

# Load data
df = load_raw_data("sales_history")

# Calculate dimension
result = calculate_consumption_per_part_location(df)
```

### As Dagster Asset

```bash
# Materialize the consumption dimension
dagster asset materialize -f src/definitions.py --select consumption_per_part_location
```

## Example Output

```
part_number | location | total_quantity | total_days | avg_daily_consumption | num_months
------------|----------|----------------|------------|----------------------|------------
AAV392076   | K2       | 1836           | 1445       | 1.270588             | 45
AAV392076   | M2       | 3960           | 1445       | 2.740484             | 45
```

**Note**: `total_days` (1445) represents days from `first_date` (2022-01-31) to today, not just the sum of days in the 45 months with data.

## Notes

- **Full period calculation**: The average daily consumption is calculated over the **entire period from first_date to today**, not just months with data. This provides a true average rate.
- **Monthly aggregation**: The source data is monthly, so daily consumption is an average over the full period
- **Multiple types**: Quantities are summed across all consumption types (Domestic, International, Kits, etc.) for the same month
- **Date handling**: Correctly handles leap years and calculates absolute days from first_date to today
- **Zero consumption**: Parts/locations with no consumption are excluded from results
- **Negative quantities**: Negative quantities (returns/adjustments) are filtered out

## Sophisticated Enhancements for Sparse Data

The consumption dimension includes sophisticated statistical enhancements to handle sparse, noisy data:

### Sparse Data Enhancements
- **Weighted estimates**: Months weighted by recency (exponential decay); CIs use effective sample size
- **Borrow strength**: Part/location priors for <3 months → "best guess" with `used_borrow_strength` and `low_precision`. See *Borrow strength (used_borrow_strength)* below.
- **Gap-aware recency**: Quality score penalises long gaps between last two observations
- **Full-period reference**: `avg_daily_consumption_no_decay` is total_quantity/total_days (no recency decay); use for comparison with decay-weighted `avg_daily_consumption`

### Confidence Intervals
- **95% CIs**: From weighted variance and effective N
- **Standard Error**: Measure of estimate precision

### Data Quality Scoring
- **Data Quality Score (0-100)**: Data density + sample size + recency − gap penalty
- **Confidence Levels**: high (≥12), medium (6-11), low (3-5), low_precision (1-2), insufficient (0)
- **Sufficient Data Flag**: ≥3 months of data

### Borrow strength (used_borrow_strength)

When a part-location has **&lt;3 months** of data, the estimate can be improved by "borrowing" from:

1. **Part prior**: Mean consumption of **the same part** at **other locations** that have ≥3 months of data. Same SKU at other warehouses gives a plausible rate for this part.
2. **Location prior**: Mean consumption at **this location** across **other parts** that have ≥3 months of data. Same warehouse’s overall activity level gives a plausible scale.

The blended estimate is `(n × own_avg + 1 × prior) / (n + 1)` (or the prior alone if n=0). So we do **not** use "other parts’ consumption" to predict this part in isolation; we use (a) the same part elsewhere and (b) this location’s general level. Both are informative: the part prior is product-specific, the location prior is location-specific. `used_borrow_strength` is set to True whenever this blend was applied.

### Usage Recommendations
- **Filter by `has_sufficient_data`**: Use `has_sufficient_data == True` to filter reliable calculations
- **Use confidence intervals**: For critical decisions, consider the full range (lower to upper CI) rather than just the point estimate
- **Check data quality score**: Higher scores (>70) indicate more reliable estimates
- **Consider confidence level**: "High" confidence calculations are most reliable for planning

### Uncertainty propagation (pipeline)

Uncertainty from consumption is passed along the pipeline and used where it matters:

- **Consumption** outputs: `avg_daily_consumption_lower_95ci`, `avg_daily_consumption_upper_95ci`, `consumption_std_error`, `confidence_level`, `data_quality_score`.
- **Time to stockout** uses consumption CIs to compute `days_to_stockout_lower_95ci` and `days_to_stockout_upper_95ci` (worst/best case days until stockout).
- **Supplier reliability** feeds into **expected arrival coverage** and **PO coverage adequacy**: lower reliability widens `effective_consumption_upper_95ci`, so coverage is judged more conservatively when suppliers are unreliable.
- **Expected arrival coverage** and **PO coverage adequacy** use consumption CIs (and supplier reliability) to compute coverage and `coverage_marginal`.
- **Reorder recommendation** uses time_to_stockout, **PO coverage**, **expected arrival coverage** (covered → no reorder; marginal → `needs_attention`), and **backorder severity** for prioritization: `reorder_priority = 0.6*urgency_score + 0.4*severity_score`.

Downstream dimensions accept and forward these columns so that coverage and urgency decisions can use worst-case or best-case demand where appropriate. See each dimension’s docstring for which uncertainty columns it expects and forwards.

## Testing

Run the test suite:

```bash
# Run all consumption dimension tests
pytest tests/test_consumption_dimension.py -v

# Run specific test class
pytest tests/test_consumption_dimension.py::TestDaysInMonth -v

# Run with integration tests (requires data files)
pytest tests/test_consumption_dimension.py -v -m integration
```

## Implementation Details

### Days Calculation

The calculation uses **absolute days from first_date to today**:
- Finds the earliest date (`first_date`) for each part-location combination
- Calculates total days from `first_date` to today (inclusive)
- This represents the full period, not just months with data
- Example: If first_date is 2022-01-31 and today is 2026-01-14, total_days = 1445

**Note**: The `calculate_days_in_month()` function is no longer used in the main calculation, but remains available for other purposes.

### Aggregation Logic

1. **Filter**: `Quantity > 0` (exclude zero and negative)
2. **Monthly aggregation**: Group by `PartNumber + Location + Date`, sum `Quantity` across Types
3. **Part-location aggregation**: Sum quantities across all months with data
4. **Date range**: Find `first_date` (earliest) and `last_date` (latest) for each part-location
5. **Total days calculation**: Calculate days from `first_date` to today (inclusive)
6. **Average calculation**: `avg_daily_consumption = total_quantity / total_days`

This ensures:
- Quantities are properly aggregated across consumption types
- The average represents consumption over the **full period**, not just active months
- The calculation provides a true average daily rate from first consumption to today

---

## Time to Stockout Dimension

### Overview

Calculates **days until stockout per part number per location** by combining current inventory levels with average daily consumption rates.

### Output Schema

The dimension produces a DataFrame with the following columns:

- `part_number` (str): Part number identifier
- `location` (str): Location code where inventory is tracked
- `quantity_available` (int64): Current quantity available for sale at location
- `total_availability` (int64): Total availability at location (LocationDetails.TotalAvailability)
- `avg_daily_consumption` (float64): Average daily consumption rate (from consumption dimension)
- `days_to_stockout` (float64): **Days until stockout** = quantity_available / avg_daily_consumption
  - `0.0` if already out of stock (quantity <= 0)
  - `None` if no consumption data or consumption is zero/negative
- `days_to_stockout_lower_95ci` (float64): Lower bound of 95% prediction interval (worst case: higher consumption = sooner stockout)
- `days_to_stockout_upper_95ci` (float64): Upper bound of 95% prediction interval (best case: lower consumption = later stockout)
- `is_out_of_stock` (bool): True if quantity_available <= 0
- `has_consumption_data` (bool): True if consumption data exists for this part-location
- `consumption_std_error` (float64): Standard error of consumption estimate
- `consumption_data_quality_score` (float64): Data quality score (0-100) from consumption dimension
- `consumption_confidence_level` (str): Confidence level ("high", "medium", "low", "insufficient")
- `has_sufficient_consumption_data` (bool): True if consumption has sufficient data (≥3 months)
- `datetime_updated` (str): Most recent inventory snapshot timestamp

### Calculation Method

1. **Flatten inventory data**: Explode `LocationDetails` nested array to get per-location inventory
2. **Get latest snapshot**: For each part-location, use the most recent inventory snapshot
3. **Join with consumption**: Left join inventory with consumption dimension on part_number + location
4. **Calculate days to stockout**:
   - If `quantity_available <= 0`: `days_to_stockout = 0.0` (already out of stock)
   - If `avg_daily_consumption` is null: `days_to_stockout = None` (no consumption data)
   - If `avg_daily_consumption <= 0`: `days_to_stockout = None` (won't run out)
   - Otherwise: `days_to_stockout = quantity_available / avg_daily_consumption`
5. **Calculate prediction intervals**:
   - `days_to_stockout_lower_95ci = quantity_available / avg_daily_consumption_upper_95ci` (worst case)
   - `days_to_stockout_upper_95ci = quantity_available / avg_daily_consumption_lower_95ci` (best case)
6. **Propagate consumption quality metrics**: Include data quality score, confidence level, and sufficient data flag from consumption dimension

### Data Sources

- **qoh_history**: Current inventory levels per location
  - `PartNumber`: Part identifier
  - `LocationDetails`: Nested array with per-location inventory
    - `LocationDetails.Location`: Location code
    - `LocationDetails.QuantityAvailable`: Quantity available at location
    - `LocationDetails.TotalAvailability`: Total availability at location
  - `DateTimeUpdated`: Snapshot timestamp
- **consumption_per_part_location**: Average daily consumption rates (from consumption dimension)

### Usage

#### As Python Function

```python
from src.dimensions.time_to_stockout import calculate_time_to_stockout
from src.exploration import load_raw_data

# Load data
qoh_df = load_raw_data("qoh_history")
consumption_df = load_raw_data("consumption_per_part_location")  # Or calculate it

# Calculate dimension
result = calculate_time_to_stockout(qoh_df, consumption_df)
```

#### As Dagster Asset

```bash
# Materialize the time to stockout dimension
dagster asset materialize -f src/definitions.py --select time_to_stockout
```

### Example Output

```
part_number | location | quantity_available | avg_daily_consumption | days_to_stockout | days_to_stockout_lower_95ci | days_to_stockout_upper_95ci | consumption_data_quality_score | consumption_confidence_level
------------|----------|-------------------|----------------------|------------------|----------------------------|----------------------------|--------------------------------|---------------------------
AAV392076   | K2       | 100               | 1.27                 | 78.74            | 71.58                      | 87.72                      | 75.0                          | high
AAV392076   | M2       | 0                 | 2.74                 | 0.0              | 0.0                        | 0.0                        | 80.0                          | high
BBV123456   | K2       | 50                | null                 | null             | null                       | null                       | 0.0                           | insufficient
```

### Notes

- **Out of stock handling**: Parts with `quantity_available <= 0` are marked as out of stock with `days_to_stockout = 0.0`
- **Missing consumption data**: If consumption data doesn't exist for a part-location, `days_to_stockout = None`
- **Zero consumption**: If consumption is zero or negative, `days_to_stockout = None` (won't run out)
- **Multiple snapshots**: If multiple inventory snapshots exist, the most recent one is used
- **LocationDetails flattening**: The nested `LocationDetails` array is exploded to create one row per location

### Sophisticated Enhancements

The time_to_stockout dimension includes sophisticated enhancements to handle uncertainty in consumption estimates:

- **Prediction Intervals**: Uses consumption confidence intervals to calculate prediction intervals for stockout dates. The lower bound represents the worst case (higher consumption = sooner stockout), while the upper bound represents the best case (lower consumption = later stockout).
- **Data Quality Propagation**: Includes consumption data quality metrics (quality score, confidence level, sufficient data flag) to help users understand the reliability of stockout predictions.
- **Uncertainty Awareness**: Users can see the range of possible stockout dates, not just point estimates, which is critical for inventory planning with sparse data.

### Testing

Run the test suite:

```bash
# Run all time to stockout tests
pytest tests/test_time_to_stockout.py -v

# Run specific test class
pytest tests/test_time_to_stockout.py::TestTimeToStockoutBasic -v

# Run with integration tests (requires data files)
pytest tests/test_time_to_stockout.py -v -m integration
```

### Implementation Details

#### LocationDetails Flattening

The `qoh_history` index stores `LocationDetails` as a nested array of structs. The dimension:
1. Explodes the `LocationDetails` array using Polars `explode()`
2. Extracts fields from the struct: `Location`, `QuantityAvailable`, `TotalAvailability`
3. Creates one row per part-location combination

#### Days to Stockout Calculation

The calculation uses simple division:
- `days_to_stockout = quantity_available / avg_daily_consumption`

Edge cases are handled:
- **Out of stock**: Returns `0.0` immediately
- **No consumption data**: Returns `None` (cannot predict)
- **Zero/negative consumption**: Returns `None` (won't run out)

This provides a straightforward prediction of when inventory will be depleted based on current consumption rates.

---

## Parts Out of Stock Dimension

### Overview

Identifies which parts are currently out of stock (QuantityAvailable <= 0) at any location. This dimension provides a simple, critical alert for immediate stockout situations.

### Design Rationale

- **Purpose**: Provides a critical alert for immediate stockout situations that require urgent attention. This is a foundational dimension that other dimensions (like location_priority) depend on.
- **QuantityAvailable vs TotalAvailability**: Uses QuantityAvailable for stockout/availability logic because it accounts for reserved/allocated inventory. TotalAvailability (on-hand + available + make) is exposed as `total_availability` for reference.
- **Location-Specific**: Identifies stockouts per location because restocking decisions are location-specific. A part may be out of stock at one location but available at another, requiring different actions.
- **Most Recent Snapshot**: Uses the most recent inventory snapshot per part-location to ensure current status (inventory data may have multiple snapshots over time).
- **Simple Threshold**: Uses <= 0 threshold for clarity - any non-positive available quantity indicates a stockout situation.

### Output Schema

- `part_number` (str): Part number identifier
- `location` (str): Location code
- `quantity_available` (int64): Current quantity available (<= 0 for out of stock)
- `total_availability` (int64): Total availability at location (LocationDetails.TotalAvailability)
- `datetime_updated` (str): Most recent inventory snapshot timestamp

### Calculation Method

1. **Flatten LocationDetails**: Explode nested LocationDetails array to get per-location inventory
2. **Get latest snapshot**: For each part-location, use the most recent inventory snapshot
3. **Filter**: Select only parts with `quantity_available <= 0`

### Data Source

- **qoh_history**: Current inventory levels per location

### Usage

```python
from src.dimensions.parts_out_of_stock import calculate_parts_out_of_stock
from src.exploration import load_raw_data

qoh_df = load_raw_data("qoh_history")
result = calculate_parts_out_of_stock(qoh_df)
```

---

**Note**: Consumption trend (increasing/decreasing/stable) is calculated inside the **Consumption** dimension; see *Sophisticated Enhancements* and output columns `consumption_trend`, `trend_slope`, `demand_shift` in the Consumption Dimension above.

---

## Location Priority Dimension

### Overview

Calculates priority score based on backorder dollar value, customer type, and order fill rate per location.

**Important**: This dimension aggregates all backorder records per part-location combination. If there are multiple backorder records for the same part-location, their quantities and dollar amounts are summed.

### Calculation Details

The priority score (0-100) is calculated from three components:

1. **Dollar Value Component** (up to 50 points):
   - Sums all `BackOrderDollarAmount` values for the part-location
   - Parses dollar amounts from strings (removes $ and commas)
   - Normalizes relative to the maximum dollar value in the dataset
   - Formula: `(backorder_dollar_value / max_dollar_value) * 50`

2. **Customer Type Component** (up to 20 points):
   - Uses the most common customer type for the part-location
   - Weights: Domestic=1.0 (0 points), Export=1.5 (10 points), Canada/Mexico=1.2 (4 points)
   - Formula: `(customer_type_priority - 1.0) * 20`

3. **Fill Rate Impact Component** (up to 30 points):
   - Uses average `OrderFillRate` across all backorder records
   - Lower fill rate = higher priority (inverse relationship)
   - Formula: `(1.0 - avg_fill_rate) * 30`

**Total**: `priority_score = dollar_score + customer_score + fill_rate_score` (clipped to 0-100)

### Output Schema

- `part_number` (str): Part number
- `location` (str): Location code
- `priority_score` (float64): Priority score (0-100, higher = more critical)
- `backorder_dollar_value` (float64): Total backorder dollar value (sum of all records)
- `customer_type_priority` (float64): Customer type priority weight
- `fill_rate_impact` (float64): Impact of low fill rate (1.0 - avg_fill_rate)
- `quantity_backordered` (int64): Total quantity backordered (sum of all records)
- `is_out_of_stock` (bool): Whether part is out of stock

### Data Sources

- **sales_backorders**: Backorder data (aggregated by PartNumber + Location)
- **parts_out_of_stock**: Stockout status (optional)

### Example

For part ARC305077 @ L9:
- 6 backorder records with quantities: 15, 5, 5, 15, 15, 5
- `quantity_backordered` = 60 (sum of all records)
- Dollar amounts: $14,428.35, $4,809.45, $4,809.45, $14,428.35, $14,428.35, $4,809.45
- `backorder_dollar_value` = $57,713.40 (sum of all records)

---

## Backorder Impact Severity Dimension

### Overview

Calculates severity of backorders based on dollar value, customer type, and fill rate per location.

**Important**: This dimension aggregates all backorder records per part-location combination. If there are multiple backorder records for the same part-location, their quantities and dollar amounts are summed.

### Calculation Details

The severity score (0-100) is calculated from four components:

1. **Dollar Value Component** (up to 40 points):
   - Sums all `BackOrderDollarAmount` values for the part-location
   - Normalizes relative to the maximum dollar value in the dataset
   - Formula: `(backorder_dollar_value / max_dollar_value) * 40`

2. **Customer Type Component** (up to 25 points):
   - Uses the most common customer type for the part-location
   - Weights: Domestic=1.0, Export=1.8, Canada/Mexico=1.3
   - Formula: `((customer_severity_weight - 1.0) / 0.8) * 25`

3. **Fill Rate Component** (up to 25 points):
   - Uses average `OrderFillRate` across all backorder records
   - Lower fill rate = higher severity
   - Formula: `(1.0 - fill_rate) * 25`

4. **Quantity Component** (up to 10 points):
   - Sums all `QuantityBackOrdered` values for the part-location
   - Normalizes relative to the maximum quantity in the dataset
   - Formula: `(quantity_backordered / max_quantity) * 10`

**Total**: `severity_score = dollar_score + customer_score + fill_rate_score + quantity_score` (clipped to 0-100)

### Output Schema

- `part_number` (str): Part number
- `location` (str): Location code
- `severity_score` (float64): Severity score (0-100, higher = more severe)
- `backorder_dollar_value` (float64): Total backorder dollar value (sum of all records)
- `customer_type` (str): Primary customer type (most common)
- `fill_rate` (float64): Average order fill rate (0.0-1.0)
- `quantity_backordered` (int64): Total quantity backordered (sum of all records)

### Data Source

- **sales_backorders**: Backorder data (aggregated by PartNumber + Location)

---

## Supplier Reliability Per Location Dimension

### Overview

Calculates supplier performance metrics (lead time variance, on-time delivery rate) per location. This dimension helps identify reliable suppliers for inventory planning decisions.

### Design Rationale

- **Purpose**: Supplier reliability is critical for inventory planning - unreliable suppliers require higher safety stock and earlier reorder points. This dimension helps identify which suppliers can be trusted with lower safety margins.
- **Multi-Metric Approach**: Combines lead time variance, on-time delivery rate, and average lead time into a single reliability score (0-100) for easy comparison. This avoids the complexity of managing multiple separate metrics.
- **Coefficient of Variation**: Uses coefficient of variation (std/mean) for lead time variance to normalize across different average lead times. A 5-day variance is more significant for a 10-day average (50% variation) than for a 30-day average (17% variation).
- **On-Time Tolerance**: Uses 10% tolerance (actual <= expected * 1.1) for on-time delivery to account for reasonable delays while still penalizing significant lateness.
- **Score Components**:
  - On-time delivery rate: 0-50 points (most important - reliability is about predictability)
  - Low lead time variance: 0-30 points (consistency matters)
  - Reasonable average lead time: 0-20 points (shorter is better, but not too low to avoid unrealistic expectations)
- **Location-Specific**: Calculates per location because supplier performance can vary by location (different warehouses, regional logistics, local supplier relationships).

### Output Schema

- `part_number` (str): Part number
- `location` (str): Location code
- `supplier` (str): Supplier code
- `reliability_score` (float64): Reliability score (0-100, higher = more reliable)
- `avg_lead_time` (float64): Average lead time in days
- `lead_time_variance` (float64): Variance in lead times (coefficient of variation, lower = more reliable)
- `on_time_delivery_rate` (float64): Percentage of deliveries on time (0.0-1.0, within 10% tolerance)
- `total_receipts` (int64): Number of receipts analyzed

### Calculation Method

1. **Calculate actual lead times**: From DateReleased and DateReceived
2. **Aggregate by part-location-supplier**: Calculate average lead time, standard deviation, and count
3. **Calculate on-time rate**: Percentage of deliveries within 10% of expected lead time
4. **Calculate variance**: Coefficient of variation (std/mean) for lead time variance
5. **Calculate reliability score**: Weighted combination of on-time rate (50%), variance (30%), and average lead time (20%)

### Data Source

- **part_receipts**: Receipt history with lead times

---

## Reorder Recommendation Dimension

### Overview

Recommends reorder when PartLeadTime > time_to_stockout per location. This dimension implements the fundamental inventory management principle: reorder when lead time exceeds time to stockout.

### Design Rationale

- **Core Rule**: Reorder when `PartLeadTime > days_to_stockout`. This is the fundamental inventory management principle - if it takes longer to receive new stock than the time until stockout, you must reorder now to avoid stockout.
- **Excludes Already Out of Stock**: Only recommends reorder for parts with positive days_to_stockout. Parts already out of stock need different actions (expedite, emergency orders, etc.).
- **Urgency Score**: Calculates urgency (0-100) based on:
  - Excess lead time (how much longer lead time is vs stockout time): 0-60 points
  - Proximity to stockout (fewer days = more urgent): 0-40 points
  This helps prioritize which reorders need immediate attention vs. those that can be planned.
- **Location-Specific**: Recommendations are per location because:
  - Lead times can vary by location (different suppliers, warehouses, logistics)
  - Stockout times vary by location (different consumption rates, inventory levels)
  - Restocking decisions are location-specific

### Output Schema

- `part_number` (str): Part number
- `location` (str): Location code
- `recommend_reorder` (bool): Whether reorder is recommended (false when PO or expected arrival coverage is adequate)
- `needs_attention` (bool): True when coverage is marginal (e.g. covered but tight or slightly short)
- `days_to_stockout` (float64): Days until stockout
- `days_to_stockout_lower_95ci` (float64): Lower bound of 95% prediction interval (worst case)
- `days_to_stockout_upper_95ci` (float64): Upper bound of 95% prediction interval (best case)
- `part_lead_time` (float64): Average lead time for this part-location
- `urgency_score` (float64): Urgency score (0-100, higher = more urgent)
- `severity_score` (float64): Backorder severity (0-100) from backorder_impact_severity when provided; 0 otherwise
- `reorder_priority` (float64): Combined priority (0-100): `0.6 * urgency_score + 0.4 * severity_score` for sorting
- `backorder_dollar_value` (float64): Total backorder dollar amount at part-location (from backorder_impact_severity when provided; 0 otherwise)
- `consumption_data_quality_score` (float64): Data quality score (0-100) from consumption dimension
- `consumption_confidence_level` (str): Confidence level ("high", "medium", "low", "insufficient")
- `has_sufficient_consumption_data` (bool): True if consumption has sufficient data (≥3 months)

### Calculation Method

1. **Get lead times**: Average PartLeadTime per part-location from part_receipts
2. **Join with time_to_stockout**: Combine lead times with stockout predictions
3. **Recommend reorder**: If `part_lead_time > days_to_stockout` and `days_to_stockout > 0`, unless PO coverage or expected arrival coverage is adequate (then no reorder)
4. **Needs attention**: Set when coverage is marginal (e.g. coverage_ratio in [0.95, 1.05])
5. **Calculate urgency**: Based on excess lead time and proximity to stockout
6. **Reorder priority**: When backorder_impact_severity is provided, `reorder_priority = 0.6*urgency_score + 0.4*severity_score` for prioritization

### Data Sources

- **time_to_stockout**: Time to stockout dimension
- **part_receipts**: Lead time data
- **po_coverage_adequacy** (optional): Covered part-locations do not get recommend_reorder; coverage_marginal sets needs_attention
- **expected_arrival_coverage** (optional): Covered part-locations do not get recommend_reorder; coverage_marginal sets needs_attention
- **backorder_impact_severity** (optional): Severity score used for reorder_priority; backorder_dollar_value is propagated to output

---

## PO Coverage Adequacy Dimension

### Overview

Checks if existing purchase orders will cover the demand gap until arrival per location. This dimension validates whether existing POs are sufficient, preventing false confidence when POs exist but are inadequate.

### Design Rationale

- **Purpose**: Validates whether existing purchase orders are sufficient to cover demand until arrival. This prevents false confidence when POs exist but are insufficient.
- **Coverage Calculation**: Compares total PO quantity (outstanding + expected arrivals) against expected consumption until arrival. Coverage is adequate if: `total_po_quantity >= consumption_until_arrival`
- **Combines Multiple Sources**: 
  - Outstanding PO quantity from part_receipts (already ordered, not yet received)
  - Expected arrival quantities from sales_backorders (scheduled arrivals)
  This provides a complete picture of incoming inventory.
- **Consumption Projection**: Uses average daily consumption to project consumption until arrival, accounting for the time gap between now and when inventory arrives.
- **Coverage Ratio**: Provides a ratio (PO quantity / consumption) for easy interpretation. Ratio >= 1.0 means adequate coverage, < 1.0 means insufficient.
- **Location-Specific**: Coverage adequacy is per location because:
  - Consumption rates vary by location
  - PO arrival dates may vary by location
  - Inventory levels vary by location
  - Coverage needs are location-specific

### Output Schema

- `part_number` (str): Part number
- `location` (str): Location code
- `coverage_adequate` (bool): Whether PO coverage is adequate (uses `effective_consumption_upper_95ci` when supplier reliability is provided)
- `coverage_marginal` (bool): True when coverage_ratio in [0.95, 1.05] (barely covered or barely short)
- `outstanding_po_quantity` (int64): Total outstanding PO quantity
- `days_until_arrival` (int64): Days until first expected arrival
- `consumption_until_arrival` (float64): Expected consumption until arrival
- `consumption_until_arrival_lower_95ci` (float64): Lower bound of 95% CI (worst case: higher consumption)
- `consumption_until_arrival_upper_95ci` (float64): Upper bound of 95% CI (best case: lower consumption)
- `effective_consumption_upper_95ci` (float64): Upper bound widened by supplier reliability when unreliable
- `coverage_ratio` (float64): Ratio of PO quantity to consumption (>=1.0 = adequate)
- `consumption_data_quality_score` (float64): Data quality score (0-100) from consumption dimension
- `consumption_confidence_level` (str): Confidence level ("high", "medium", "low", "insufficient")
- `has_sufficient_consumption_data` (bool): True if consumption has sufficient data (≥3 months)

### Calculation Method

1. **Get outstanding POs**: Sum QuantityRemaining from part_receipts per part
2. **Extract expected arrivals**: From PurchaseOrderDetails in sales_backorders
3. **Calculate total PO quantity**: Outstanding + expected arrivals
4. **Project consumption**: `consumption_until_arrival = days_until_arrival * avg_daily_consumption`; CIs from consumption lower/upper_95ci
5. **Effective upper CI**: When supplier_reliability is provided, `effective_consumption_upper_95ci = consumption_until_arrival_upper_95ci * (2 - reliability_score/100)` (wider when unreliable)
6. **Determine adequacy**: `coverage_adequate = total_po_quantity >= effective_consumption_upper_95ci` and total_po_quantity > 0 and **days_until_arrival > 0** (past-due arrivals do not count as adequate). `coverage_marginal = 0.95 <= coverage_ratio <= 1.05`

### Data Sources

- **time_to_stockout**: Time to stockout dimension
- **sales_backorders**: Expected arrival dates and quantities
- **part_receipts**: Outstanding PO quantities
- **consumption_per_part_location**: Consumption rates
- **supplier_reliability_per_location** (optional): Reliability score per part-location; widens uncertainty when low

---

## Expected Arrival Coverage Dimension

### Overview

Checks if expected PO arrivals will cover demand between now and arrival per location. This is a forward-looking validation that helps identify coverage gaps before they become critical.

### Design Rationale

- **Purpose**: Validates whether scheduled PO arrivals are sufficient to cover demand until they arrive. This is a forward-looking check that helps identify gaps before they become critical.
- **Forward-Looking Validation**: Unlike PO coverage adequacy (which checks existing POs), this dimension focuses on scheduled arrivals from PurchaseOrderDetails. This provides visibility into whether scheduled inventory is sufficient.
- **Coverage Calculation**: Compares expected arrival quantity against projected consumption. Will cover if: `arrival_quantity >= effective_consumption_upper_95ci` (or consumption_until_arrival when supplier reliability not provided)
- **Consumption Projection**: Uses average daily consumption to project consumption until arrival, accounting for the time gap between now and when inventory arrives.
- **Coverage Ratio**: Provides a ratio (arrival quantity / consumption) for easy interpretation. Ratio >= 1.0 means will cover, < 1.0 means insufficient.
- **Location-Specific**: Coverage is per location because:
  - Arrival dates and quantities may vary by location
  - Consumption rates vary by location
  - Coverage needs are location-specific

### Output Schema

- `part_number` (str): Part number
- `location` (str): Location code
- `will_cover_demand` (bool): Whether expected arrivals will cover demand (uses effective_consumption_upper_95ci when supplier reliability provided)
- `days_until_arrival` (int64): Days until first expected arrival
- `arrival_quantity` (int64): Total quantity expected to arrive
- `consumption_until_arrival` (float64): Expected consumption until arrival
- `consumption_until_arrival_lower_95ci` (float64): Lower bound of 95% CI (worst case: higher consumption)
- `consumption_until_arrival_upper_95ci` (float64): Upper bound of 95% CI (best case: lower consumption)
- `effective_consumption_upper_95ci` (float64): Upper bound widened by supplier reliability when unreliable
- `coverage_ratio` (float64): Ratio of arrival quantity to consumption (>=1.0 = will cover)
- `coverage_marginal` (bool): True when coverage_ratio in [0.95, 1.05]
- `consumption_data_quality_score` (float64): Data quality score (0-100) from consumption dimension
- `consumption_confidence_level` (str): Confidence level ("high", "medium", "low", "insufficient")
- `has_sufficient_consumption_data` (bool): True if consumption has sufficient data (≥3 months)

### Calculation Method

1. **Extract expected arrivals**: From PurchaseOrderDetails in sales_backorders
2. **Aggregate by part-location**: Sum quantities, get earliest arrival date
3. **Project consumption**: `consumption_until_arrival = days_until_arrival * avg_daily_consumption`; CIs from consumption
4. **Effective upper CI**: When supplier_reliability provided, `effective_consumption_upper_95ci = consumption_until_arrival_upper_95ci * (2 - reliability_score/100)`
5. **Determine coverage**: `will_cover_demand = arrival_quantity >= effective_consumption_upper_95ci` (and days_until_arrival > 0). `coverage_marginal = 0.95 <= coverage_ratio <= 1.05`

### Data Sources

- **time_to_stockout**: Time to stockout dimension
- **sales_backorders**: Expected arrival dates and quantities
- **consumption_per_part_location**: Consumption rates
- **supplier_reliability_per_location** (optional): Reliability score per part-location; widens uncertainty when low

---

## Testing

Run all dimension tests:

```bash
pytest tests/ -v
```

