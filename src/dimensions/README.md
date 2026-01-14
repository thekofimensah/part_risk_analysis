# Consumption Dimension

## Overview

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
