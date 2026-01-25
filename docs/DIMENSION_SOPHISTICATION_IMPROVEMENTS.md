# Dimension Sophistication Improvements for Sparse Data

**Date**: 2025-01-14  
**Purpose**: Enhance dimensions to handle sparse, noisy data more robustly using statistical methods

---

## Executive Summary

Analysis of the data reveals significant sparsity:
- **sales_history**: 86.7% zero quantity rows
- Only **45% of part-location combinations** have consumption data
- **qoh_history**: 40.3% zero/negative QuantityAvailable
- Many part-locations have **≤2 months of data** or **<20% data density**

Current dimensions use simple averages and basic calculations. To handle this sparsity robustly, we need to add:
1. **Uncertainty Quantification** - Confidence intervals, prediction intervals
2. **Data Quality Scores** - Reliability indicators for calculations
3. **Statistical Methods** - Exponential smoothing, significance testing
4. **Robust Estimators** - Handle outliers and sparse periods
5. **Minimum Sample Requirements** - Flag unreliable calculations

---

## 1. CONSUMPTION DIMENSION IMPROVEMENTS

### Current Limitations
- Simple average over full period (doesn't account for sparsity)
- No confidence intervals
- No data quality indicators
- Treats all months equally (even zero-consumption months)

### Proposed Improvements

#### 1.1 Confidence Intervals for Consumption Rate
**Rationale**: With sparse data, point estimates are unreliable. Confidence intervals show uncertainty.

**Implementation**:
- Calculate standard error: `SE = std(monthly_consumption) / sqrt(num_months)`
- 95% CI: `avg ± 1.96 * SE`
- Use bootstrap method for non-normal distributions

**New Columns**:
- `avg_daily_consumption_lower_95ci`: Lower bound of 95% confidence interval
- `avg_daily_consumption_upper_95ci`: Upper bound of 95% confidence interval
- `consumption_std_error`: Standard error of consumption estimate

#### 1.2 Data Quality Score
**Rationale**: Indicate reliability of consumption calculation based on data density and sample size.

**Components**:
- **Data Density Score** (0-50 points): `(months_with_data / total_months_span) * 50`
- **Sample Size Score** (0-30 points): `min(num_months / 12, 1.0) * 30` (12 months = full score)
- **Recency Score** (0-20 points): `(1 - days_since_last_consumption / 365) * 20` (recent data = higher score)

**New Column**:
- `data_quality_score`: 0-100, higher = more reliable

#### 1.3 Exponential Smoothing for Recent Trends
**Rationale**: Give more weight to recent consumption when data is sparse.

**Implementation**:
- Calculate exponentially weighted average: `EWMA = α * recent + (1-α) * historical`
- Use α = 0.3 (30% weight to recent 3 months)
- Only apply when sufficient data exists

**New Column**:
- `avg_daily_consumption_smoothed`: Exponentially smoothed consumption rate

#### 1.4 Minimum Sample Size Requirements
**Rationale**: Flag calculations based on insufficient data.

**Implementation**:
- Require minimum 3 months of data for reliable calculation
- Flag as "insufficient_data" if < 3 months
- Provide "low_confidence" flag if < 6 months

**New Columns**:
- `has_sufficient_data`: Boolean (≥3 months)
- `confidence_level`: "high" (≥12 months), "medium" (6-11 months), "low" (3-5 months), "insufficient" (<3 months)

---

## 2. CONSUMPTION VELOCITY DIMENSION IMPROVEMENTS

### Current Limitations
- Simple 3-month comparison (may be unreliable with sparse data)
- No statistical significance testing
- Fixed 10% threshold (may not be appropriate for all parts)

### Proposed Improvements

#### 2.1 Statistical Significance Testing for Trends
**Rationale**: Distinguish real trends from random variation in sparse data.

**Implementation**:
- Use Mann-Kendall test for trend significance
- Calculate p-value for trend
- Only mark as "increasing"/"decreasing" if p < 0.05

**New Columns**:
- `trend_p_value`: Statistical significance of trend
- `trend_statistically_significant`: Boolean (p < 0.05)
- `trend_magnitude`: Effect size (Cohen's d or similar)

#### 2.2 Adaptive Threshold Based on Variability
**Rationale**: Fixed 10% threshold may be too sensitive for high-variance parts, too insensitive for stable parts.

**Implementation**:
- Calculate coefficient of variation (CV) of monthly consumption
- Adjust threshold: `threshold = max(0.10, CV * 0.5)`
- More variable parts need larger changes to be significant

**New Column**:
- `trend_threshold_used`: Actual threshold used for this part-location

#### 2.3 Trend Confidence Score
**Rationale**: Indicate reliability of trend detection.

**Components**:
- Sample size (more months = higher confidence)
- Statistical significance (significant = higher confidence)
- Consistency (consistent trend = higher confidence)

**New Column**:
- `trend_confidence_score`: 0-100, higher = more reliable trend

---

## 3. TIME TO STOCKOUT DIMENSION IMPROVEMENTS

### Current Limitations
- Point estimate only (no uncertainty)
- Assumes constant consumption rate
- Doesn't account for consumption variability

### Proposed Improvements

#### 3.1 Prediction Intervals for Stockout Date
**Rationale**: Show uncertainty in stockout prediction.

**Implementation**:
- Use consumption confidence intervals
- Calculate optimistic (upper CI) and pessimistic (lower CI) stockout dates
- Account for consumption variability

**New Columns**:
- `days_to_stockout_lower_95pi`: Lower bound of 95% prediction interval
- `days_to_stockout_upper_95pi`: Upper bound of 95% prediction interval
- `stockout_uncertainty_days`: Range of uncertainty (upper - lower)

#### 3.2 Stockout Probability
**Rationale**: Probability-based approach for risk assessment.

**Implementation**:
- Use consumption distribution (if available)
- Calculate probability of stockout within lead time
- Monte Carlo simulation for complex distributions

**New Column**:
- `stockout_probability_30d`: Probability of stockout in next 30 days
- `stockout_probability_60d`: Probability of stockout in next 60 days

#### 3.3 Consumption Variability Adjustment
**Rationale**: Account for consumption variability in stockout prediction.

**Implementation**:
- Use safety stock concept: `adjusted_days = days - (safety_factor * std_dev)`
- Safety factor based on desired service level (e.g., 1.65 for 95% service level)

**New Column**:
- `days_to_stockout_adjusted`: Adjusted for consumption variability

---

## 4. SUPPLIER RELIABILITY DIMENSION IMPROVEMENTS

### Current Limitations
- Requires multiple receipts (may be sparse)
- No confidence intervals for reliability score
- Doesn't account for small sample sizes

### Proposed Improvements

#### 4.1 Minimum Receipt Requirements
**Rationale**: Flag unreliable supplier metrics based on insufficient data.

**Implementation**:
- Require minimum 3 receipts for reliable calculation
- Flag as "insufficient_data" if < 3 receipts
- Use "low_confidence" flag for 3-5 receipts

**New Columns**:
- `has_sufficient_receipts`: Boolean (≥3 receipts)
- `reliability_confidence_level`: "high", "medium", "low", "insufficient"

#### 4.2 Confidence Intervals for Reliability Metrics
**Rationale**: Show uncertainty in supplier performance estimates.

**Implementation**:
- Bootstrap confidence intervals for on-time rate
- Confidence intervals for lead time variance
- Account for small sample sizes

**New Columns**:
- `on_time_rate_lower_95ci`: Lower bound of 95% CI
- `on_time_rate_upper_95ci`: Upper bound of 95% CI
- `lead_time_variance_lower_95ci`: Lower bound of variance CI

#### 4.3 Bayesian Reliability Estimation
**Rationale**: Better handle sparse supplier data using prior information.

**Implementation**:
- Use Beta distribution for on-time rate (Bayesian updating)
- Prior: industry average or company average
- Posterior: updated with observed data

**New Column**:
- `reliability_score_bayesian`: Bayesian estimate (more robust for small samples)

---

## 5. REORDER RECOMMENDATION DIMENSION IMPROVEMENTS

### Current Limitations
- Binary recommendation (no uncertainty)
- Doesn't account for consumption variability
- Fixed urgency calculation

### Proposed Improvements

#### 5.1 Recommendation Confidence
**Rationale**: Indicate reliability of reorder recommendation.

**Components**:
- Consumption data quality
- Lead time reliability
- Stockout prediction uncertainty

**New Column**:
- `recommendation_confidence`: 0-100, higher = more reliable

#### 5.2 Risk-Adjusted Urgency Score
**Rationale**: Account for uncertainty in calculations.

**Implementation**:
- Adjust urgency based on prediction intervals
- Higher uncertainty = higher urgency (conservative approach)
- Account for worst-case scenarios

**New Column**:
- `urgency_score_risk_adjusted`: Urgency adjusted for uncertainty

#### 5.3 Optimal Reorder Quantity
**Rationale**: Suggest not just "when" but "how much".

**Implementation**:
- Economic Order Quantity (EOQ) if applicable
- Safety stock calculation
- Consider consumption variability

**New Column**:
- `suggested_reorder_quantity`: Recommended order quantity
- `safety_stock_required`: Safety stock needed

---

## 6. LOCATION PRIORITY & BACKORDER SEVERITY IMPROVEMENTS

### Current Limitations
- Simple aggregation (no outlier handling)
- No confidence in priority scores
- Fixed weights (may not be optimal)

### Proposed Improvements

#### 6.1 Outlier Detection and Handling
**Rationale**: Sparse data may have outliers that skew priorities.

**Implementation**:
- Use IQR method to detect outliers in dollar amounts
- Cap outliers at 95th percentile
- Flag extreme values for review

**New Columns**:
- `has_outliers`: Boolean indicating outlier presence
- `outlier_adjusted_score`: Score after outlier handling

#### 6.2 Priority Score Confidence
**Rationale**: Indicate reliability of priority calculation.

**Components**:
- Number of backorder records (more = higher confidence)
- Data completeness
- Outlier presence

**New Column**:
- `priority_confidence_score`: 0-100, higher = more reliable

---

## 7. IMPLEMENTATION PRIORITY

### High Priority (Implement First)
1. ✅ **Data Quality Scores** - Essential for all dimensions
2. ✅ **Confidence Intervals for Consumption** - Critical for predictions
3. ✅ **Minimum Sample Size Requirements** - Prevent unreliable calculations
4. ✅ **Prediction Intervals for Time to Stockout** - Show uncertainty

### Medium Priority (Implement Next)
1. **Statistical Significance Testing** - For trend detection
2. **Exponential Smoothing** - Better handling of sparse data
3. **Outlier Detection** - For priority/severity dimensions
4. **Confidence Intervals for Supplier Reliability** - Better supplier assessment

### Low Priority (Nice to Have)
1. **Bayesian Methods** - Advanced statistical approach
2. **Monte Carlo Simulation** - For complex probability calculations
3. **Optimal Reorder Quantity** - EOQ calculations
4. **Adaptive Thresholds** - Dynamic thresholds based on variability

---

## 8. TECHNICAL IMPLEMENTATION NOTES

### Statistical Libraries
- Use `scipy.stats` for statistical tests
- Use `numpy` for bootstrap methods
- Consider `statsmodels` for advanced time series

### Performance Considerations
- Bootstrap methods can be slow - use sampling for large datasets
- Cache statistical calculations where possible
- Parallelize where applicable

### Testing Strategy
- Unit tests for each statistical method
- Integration tests with sparse data scenarios
- Edge case testing (very sparse, outliers, etc.)

---

## 9. EXAMPLE: ENHANCED CONSUMPTION OUTPUT

### Current Output
```
part_number | location | avg_daily_consumption | num_months
PART1       | LOC1     | 2.5                   | 3
```

### Enhanced Output
```
part_number | location | avg_daily_consumption | avg_daily_consumption_lower_95ci | avg_daily_consumption_upper_95ci | data_quality_score | confidence_level | has_sufficient_data
PART1       | LOC1     | 2.5                  | 1.2                             | 3.8                             | 45                 | low              | true
```

This provides:
- **Uncertainty**: Confidence interval shows range of possible values
- **Quality**: Data quality score indicates reliability
- **Confidence**: Confidence level categorizes reliability
- **Validation**: Has sufficient data flag for filtering

---

## 10. DOCUMENTATION UPDATES NEEDED

1. Update dimension READMEs with new columns
2. Document statistical methods used
3. Explain confidence intervals and prediction intervals
4. Provide interpretation guidelines
5. Add examples of using quality scores

---

## CONCLUSION

These improvements will make dimensions significantly more robust for sparse, noisy data by:
- **Quantifying uncertainty** (confidence intervals, prediction intervals)
- **Indicating reliability** (data quality scores, confidence levels)
- **Using robust methods** (exponential smoothing, outlier handling)
- **Flagging unreliable calculations** (minimum sample requirements)

This transforms dimensions from simple point estimates to sophisticated, uncertainty-aware metrics suitable for production inventory management decisions.
