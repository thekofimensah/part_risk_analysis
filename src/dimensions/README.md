# Dimensions

This directory contains dimension calculation modules for parts inventory management.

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
- `num_months` (int64): Number of months with consumption data
- `first_date` (str): First date (month-end) with consumption
- `last_date` (str): Last date (month-end) with consumption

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
- `quantity_on_hand` (int64): Current quantity on hand at location
- `avg_daily_consumption` (float64): Average daily consumption rate (from consumption dimension)
- `days_to_stockout` (float64): **Days until stockout** = quantity_available / avg_daily_consumption
  - `0.0` if already out of stock (quantity <= 0)
  - `None` if no consumption data or consumption is zero/negative
- `is_out_of_stock` (bool): True if quantity_available <= 0
- `has_consumption_data` (bool): True if consumption data exists for this part-location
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

### Data Sources

- **qoh_history**: Current inventory levels per location
  - `PartNumber`: Part identifier
  - `LocationDetails`: Nested array with per-location inventory
    - `LocationDetails.Location`: Location code
    - `LocationDetails.QuantityAvailable`: Quantity available at location
    - `LocationDetails.QuantityOnHand`: Quantity on hand at location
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
part_number | location | quantity_available | avg_daily_consumption | days_to_stockout | is_out_of_stock
------------|----------|-------------------|----------------------|------------------|----------------
AAV392076   | K2       | 100               | 1.27                 | 78.74            | false
AAV392076   | M2       | 0                 | 2.74                 | 0.0              | true
BBV123456   | K2       | 50                | null                 | null             | false
```

### Notes

- **Out of stock handling**: Parts with `quantity_available <= 0` are marked as out of stock with `days_to_stockout = 0.0`
- **Missing consumption data**: If consumption data doesn't exist for a part-location, `days_to_stockout = None`
- **Zero consumption**: If consumption is zero or negative, `days_to_stockout = None` (won't run out)
- **Multiple snapshots**: If multiple inventory snapshots exist, the most recent one is used
- **LocationDetails flattening**: The nested `LocationDetails` array is exploded to create one row per location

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
2. Extracts fields from the struct: `Location`, `QuantityAvailable`, `QuantityOnHand`
3. Creates one row per part-location combination

#### Days to Stockout Calculation

The calculation uses simple division:
- `days_to_stockout = quantity_available / avg_daily_consumption`

Edge cases are handled:
- **Out of stock**: Returns `0.0` immediately
- **No consumption data**: Returns `None` (cannot predict)
- **Zero/negative consumption**: Returns `None` (won't run out)

This provides a straightforward prediction of when inventory will be depleted based on current consumption rates.
