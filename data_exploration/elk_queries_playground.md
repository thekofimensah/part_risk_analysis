# ELK Queries Playground

**Purpose**: This file is for testing and iterating on individual queries. Queries here are experimental and may be broken or incomplete. Once validated, they can be moved to `elk_queries.md`.

**Workflow**:
1. Add a query below with a description of what you're testing
2. Test it manually in Kibana/Elasticsearch
3. Provide feedback on results or errors
4. Iterate on adjustments based on feedback
5. Once validated, move to `elk_queries.md`

---

## Current Test Query

### Query Description
filter for buckets with docs > 0

### Query
```
GET qoh_history/_search
{
  "size": 0,
  "aggs": {
    "by_part": {
      "terms": {
        "field": "PartNumber.keyword",
        "size": 100
      },
      "aggs": {
        "by_location": {
          "terms": {
            "field": "LocationDetails.Location.keyword",
            "size": 10
          },
          "aggs": {
            "location_stockout_check": {
              "filter": {
                "range": {
                  "LocationDetails.QuantityAvailable": {
                    "lte": -1
                  }
                }
              },
              "aggs": {
                "by_date": {
                  "date_histogram": {
                    "field": "DateTimeUpdated",
                    "calendar_interval": "1d",
                    "min_doc_count": 1
                  },
                  "aggs": {
                    "stockout_count": {
                      "filter": {
                        "range": {
                          "LocationDetails.QuantityAvailable": {
                            "lte": -1
                          }
                        }
                      }
                    },
                    "filter_stockout_days": {
                      "bucket_selector": {
                        "buckets_path": {
                          "stockouts": "stockout_count._count"
                        },
                        "script": "params.stockouts > 0"
                      }
                    }
                  }
                }
              }
            },
            "filter_locations_with_stockouts": {
              "bucket_selector": {
                "buckets_path": {
                  "stockout_docs": "location_stockout_check._count"
                },
                "script": "params.stockout_docs > 0"
              }
            }
          }
        }
      }
    }
  }
}
```

**Note**: The issue is that `LocationDetails` is an array, so when a document has stockouts in one location, the `terms` aggregation on `LocationDetails.Location.keyword` will still show all locations from that document's array. The `location_stockout_check` filter helps, but it checks if ANY location in the array has stockouts, not necessarily the specific location in the bucket.

**Alternative approach** (if the above still shows all locations):
Since we can't easily filter by specific location in an array, you may need to post-process the results to only keep location buckets where `location_stockout_check._count > 0` AND where the location actually appears in stockout documents.

**Post-processing required**: Elasticsearch cannot identify consecutive periods directly. You need to process the `stockout_timeline.buckets` array to:
1. Iterate through daily buckets in order
2. Identify gaps (when `key` difference > 1 day = 86400000 ms)
3. Group consecutive days into periods
4. Calculate duration = count of consecutive days
5. Use `period_start_date` as the start date for each period

**Example Python logic**:
```python
def identify_periods(buckets):
    periods = []
    current_period = None
    
    for bucket in buckets:
        date = bucket['key']  # timestamp in ms
        if current_period is None:
            # Start new period
            current_period = {
                'start_date': bucket['period_start_date']['value_as_string'],
                'start_timestamp': date,
                'days': 1
            }
        elif date - current_period['start_timestamp'] == (current_period['days'] * 86400000):
            # Consecutive day - extend period
            current_period['days'] += 1
        else:
            # Gap detected - save current period and start new one
            periods.append(current_period)
            current_period = {
                'start_date': bucket['period_start_date']['value_as_string'],
                'start_timestamp': date,
                'days': 1
            }
    
    # Don't forget the last period
    if current_period:
        periods.append(current_period)
    
    return periods
```

### Test Results / Feedback
[Add your observations, errors, or results here]

### Notes:
- **Goal**: Get each continuous stockout period with start date and duration (e.g., "June 1-7 (7 days)" and "October 10-19 (10 days)" as separate entries)
- **Limitation**: Elasticsearch cannot automatically identify consecutive periods - it only provides daily buckets
- **Solution**: Query provides daily buckets in chronological order; post-process to identify consecutive periods
- **Query approach**: 
  - Filter for stockouts (`QuantityAvailable <= 0`)
  - Group by part, then by location
  - Use date_histogram with `calendar_interval: "1d"` to get daily buckets
  - Order buckets ascending by date
  - Each bucket represents one day of stockout
  - Post-process to group consecutive days into periods

**What the query returns:**
- `stockout_timeline.buckets[]` - array of daily buckets, ordered chronologically
- Each bucket has `key` (timestamp) and `period_start_date` (min DateTimeUpdated for that day)
- Consecutive buckets with `key` difference = 86400000ms (1 day) = same period
- Gap > 1 day = new period starts

**Post-processing steps:**
1. Iterate through `stockout_timeline.buckets` in order
2. Check if `current_bucket.key - previous_bucket.key == 86400000` (consecutive)
3. If consecutive: extend current period, increment day count
4. If gap: save current period (start_date, duration), start new period
5. Final result: Array of periods with `{start_date, duration_days}` for each part-location combination

### Test Results / Feedback
**Note**: `LocationDetails` in `qoh_history` **is** mapped as a nested type in Elasticsearch, so nested aggregations should work correctly. However, if you see 0 documents, check your query structure - nested aggregations require proper nesting path.

**What the results meant:**
- `by_part` found documents (103 docs per part) ✓
- `by_location` with nested aggregation should work (LocationDetails is nested in qoh_history)
- If you see 0 documents, verify the nested aggregation path is correct

**Note**: `sales_backorders.LocationDetails` is **NOT nested** (regular object/array), so nested aggregations won't work there - use direct field access instead.

---

## Kibana Search Bar: Array Indexing

### Question: How to filter for a specific array element by index (e.g., element 5)?

**Answer**: Elasticsearch/Kibana does NOT support direct array indexing in queries. Here are alternatives:

**Option 1: Use location name instead of index** (Recommended)
```
PartNumber:AAE950630 AND LocationDetails.Location:L9 AND LocationDetails.QuantityAvailable <= 0
```

**Option 2: Script query** (Dev Tools only, not search bar)
```json
{
  "query": {
    "script": {
      "script": {
        "source": """
          if (params._source.LocationDetails != null && 
              params._source.LocationDetails.length > 5) {
            return params._source.LocationDetails[5].QuantityAvailable <= 0;
          }
          return false;
        """
      }
    }
  }
}
```

**Option 3: Runtime field** (Elasticsearch 7.11+)
```json
{
  "runtime_mappings": {
    "qty_at_index_5": {
      "type": "long",
      "script": {
        "source": """
          if (params._source.LocationDetails != null && 
              params._source.LocationDetails.length > 5) {
            emit(params._source.LocationDetails[5].QuantityAvailable);
          }
        """
      }
    }
  },
  "query": {
    "range": {
      "qty_at_index_5": {"lte": 0}
    }
  }
}
```

**Why array indexing doesn't work:**
- Elasticsearch arrays are stored as flattened values
- No guaranteed order preservation in queries
- Use location identifiers (Location field) instead of array indices
