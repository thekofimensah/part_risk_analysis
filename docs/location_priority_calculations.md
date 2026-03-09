# Location Priority Dimension - Calculation Details

## Overview

The `location_priority` dimension aggregates all backorder records per part-location combination and calculates a priority score (0-100) based on dollar value, customer type, and order fill rate.

## Key Concept: Aggregation

**Important**: This dimension **sums** all backorder records for each part-location combination. If there are multiple backorder records for the same part-location, their quantities and dollar amounts are aggregated.

### Example: ARC305077 @ L9

There are **6 separate backorder records** for this part-location:
- Record 1: Qty=15, $=14,428.35
- Record 2: Qty=5, $=4,809.45
- Record 3: Qty=5, $=4,809.45
- Record 4: Qty=15, $=14,428.35
- Record 5: Qty=15, $=14,428.35
- Record 6: Qty=5, $=4,809.45

**Aggregated Result**:
- `quantity_backordered` = 60 (15+5+5+15+15+5)
- `backorder_dollar_value` = $57,713.40 (sum of all dollar amounts)

## Calculation Components

### 1. Dollar Value Component (up to 50 points)

- **Aggregation**: Sums all `BackOrderDollarAmount` values for the part-location
- **Parsing**: Removes $ and commas from string values
- **Normalization**: Normalizes relative to the maximum dollar value in the entire dataset
- **Formula**: `(backorder_dollar_value / max_dollar_value) * 50`

**Example for ARC305077**:
- Total dollar value: $57,713.40
- Max in dataset: $78,192.66
- Dollar score: (57,713.40 / 78,192.66) * 50 = **36.90 points**

### 2. Customer Type Component (up to 20 points)

- **Aggregation**: Uses the most common customer type (mode) for the part-location
- **Weights**:
  - Domestic = 1.0 → 0 points
  - Export = 1.5 → 10 points
  - Canada/Mexico = 1.2 → 4 points
- **Formula**: `(customer_type_priority - 1.0) * 20`

**Example for ARC305077**:
- Primary customer type: Export (weight = 1.5)
- Customer score: (1.5 - 1.0) * 20 = **10.00 points**

### 3. Fill Rate Impact Component (up to 30 points)

- **Aggregation**: Averages all `OrderFillRate` values for the part-location
- **Logic**: Lower fill rate = higher priority (inverse relationship)
- **Formula**: `(1.0 - avg_fill_rate) * 30`

**Example for ARC305077**:
- Average fill rate: 0.199827
- Fill rate impact: 1.0 - 0.199827 = 0.800173
- Fill rate score: 0.800173 * 30 = **24.01 points**

### Total Priority Score

**Formula**: `priority_score = dollar_score + customer_score + fill_rate_score` (clipped to 0-100)

**Example for ARC305077**:
- Dollar score: 36.90
- Customer score: 10.00
- Fill rate score: 24.01
- **Total: 70.91 points**

## Understanding the Quantity Discrepancy

### Why 60 instead of 20?

The dimension shows `quantity_backordered = 60` because it **sums all backorder records** for ARC305077 @ L9. There are 6 separate records totaling 60 units.

If you're seeing 20 in the data, you might be looking at:
1. **A single backorder record** (one of the 6 records has quantity 15 or 5)
2. **Inventory QuantityAvailable** = -20 (this is different from backorder quantity)
   - `QuantityAvailable` represents current stock level (negative means backordered)
   - This is a snapshot from inventory, not a sum of backorders
3. **A filtered view** showing only some records

### Difference: Inventory vs Backorders

- **Inventory (`qoh_history`)**: Shows current stock level
  - `QuantityAvailable = -20` means 20 units are backordered at this moment
  - This is a snapshot, not a sum of all backorder records
  
- **Backorders (`sales_backorders`)**: Shows all backorder records
  - Multiple records can exist for the same part-location
  - Each record represents a different customer order or backorder entry
  - The dimension sums all these records: 15+5+5+15+15+5 = 60

### Why the Difference?

The difference (60 backordered vs -20 in inventory) can occur because:
1. **Timing**: Inventory snapshot and backorder records may be from different times
2. **Multiple Orders**: Backorders can accumulate across multiple customer orders
3. **Partial Fulfillment**: Some backorders may have been partially fulfilled
4. **Data Source Differences**: Inventory and backorders come from different systems/snapshots

## Backorder Impact Severity Dimension

Uses **location_priority** as input when available: the same backorder dollar amount is weighted by priority (higher-priority locations get a higher severity score). Otherwise the calculation is similar to location priority, but with different weights:

1. **Dollar Value**: Up to 40 points (vs 50 in priority)

2. **Customer Type**: Up to 25 points (vs 20 in priority)
   - Weights: Domestic=1.0, Export=1.8, Canada/Mexico=1.3
3. **Fill Rate**: Up to 25 points (vs 30 in priority)
4. **Quantity**: Up to 10 points (not in priority)

**Total**: `severity_score = dollar_score + customer_score + fill_rate_score + quantity_score` (clipped to 0-100)
