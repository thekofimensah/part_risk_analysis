# ELK Console Queries for Risk Scoring Dimensions

Queries to validate data distribution and time-based availability for the 5 risk scoring dimensions defined in `planing/Feasibility_Report_Parts_Risk_Scoring.txt`.

## ⚠️ Important Query Notes

### LocationDetails Field Type Difference

**Critical**: `LocationDetails` in `qoh_history` is a **regular array field**, NOT a nested type in Elasticsearch.

**Impact**:
- Nested aggregations (`"nested": {"path": "LocationDetails"}`) will return `doc_count: 0` and empty buckets
- Use `terms` aggregation directly on `LocationDetails.Location.keyword` instead
- Example working pattern:
  ```json
  "aggs": {
    "by_location": {
      "terms": {
        "field": "LocationDetails.Location.keyword",
        "size": 100
      }
    }
  }
  ```

**Why this matters**: If you see `doc_count: 0` in nested aggregations on `qoh_history.LocationDetails`, it's because the field isn't mapped as nested. Use direct field access instead.

**Note**: `sales_backorders.LocationDetails` may behave differently - verify before using nested aggregations there.

## Dimension 1: Current Problem Severity

### Active Backorder Count per Part                     CHECK
```
GET sales_backorders/_search
{
  "size": 0,
  "aggs": {
    "by_part": {
      "terms": {
        "field": "PartNumber.keyword",
        "size": 10000
      },
      "aggs": {
        "backorder_count": {
          "value_count": {
            "field": "PartNumber.keyword"
          }
        },
        "locations_affected": {
          "cardinality": {
            "field": "Location.keyword"
          }
        }
      }
    }
  }
}
```

### Backorder Dollar Value Distribution
```
GET sales_backorders/_search
{
  "size": 0,
  "runtime_mappings": {
    "backorder_value": {
      "type": "double",
      "script": """
        if (doc.containsKey('BackOrderDollarAmount') && !doc['BackOrderDollarAmount'].empty) {
          def value = doc['BackOrderDollarAmount'].value;
          if (value instanceof String) {
            emit(Double.parseDouble(value));
          } else {
            emit(value.doubleValue());
          }
        }
      """
    }
  },
  "aggs": {
    "by_part": {
      "terms": {
        "field": "PartNumber.keyword",
        "size": 10000
      },
      "aggs": {
        "total_dollar_value": {
          "sum": {
            "field": "backorder_value"
          }
        },
        "avg_fill_rate": {
          "avg": {
            "field": "OrderFillRate"
          }
        }
      }
    },
    "dollar_value_distribution": {
      "histogram": {
        "field": "backorder_value",
        "interval": 1000,
        "min_doc_count": 0
      }
    }
  }
}
```

### Current Stockout Status Over Time                           CHECK
```
GET qoh_history/_search
{
  "size": 0,
  "aggs": {
    "by_date": {
      "date_histogram": {
        "field": "DateTimeUpdated",
        "calendar_interval": "1d",
        "min_doc_count": 0
      },
      "aggs": {
        "stockout_count": {
          "filter": {
            "range": {
              "QuantityAvailable": {
                "lte": 0
              }
            }
          }
        },
        "parts_with_inventory": {
          "cardinality": {
            "field": "PartNumber.keyword"
          }
        }
      }
    }
  }
}
```

### Order Fill Rate Distribution
```
GET sales_backorders/_search
{
  "size": 0,
  "aggs": {
    "fill_rate_stats": {
      "stats": {
        "field": "OrderFillRate"
      }
    },
    "fill_rate_histogram": {
      "histogram": {
        "field": "OrderFillRate",
        "interval": 0.1,
        "min_doc_count": 0
      }
    },
    "by_part": {
      "terms": {
        "field": "PartNumber.keyword",
        "size": 10000
      },
      "aggs": {
        "avg_fill_rate": {
          "avg": {
            "field": "OrderFillRate"
          }
        }
      }
    }
  }
}
```

## Dimension 2: Inventory Depletion Risk

### Consumption Velocity (Monthly Consumption Rate)
```
GET sales_history/_search
{
  "size": 0,
  "query": {
    "range": {
      "Date": {
        "gte": "now-24M/M",
        "lte": "now/M"
      }
    }
  },
  "aggs": {
    "by_part": {
      "terms": {
        "field": "PartNumber.keyword",
        "size": 10000
      },
      "aggs": {
        "avg_monthly_consumption": {
          "avg": {
            "field": "Quantity"
          }
        },
        "consumption_trend": {
          "date_histogram": {
            "field": "Date",
            "calendar_interval": "1M",
            "min_doc_count": 0
          },
          "aggs": {
            "monthly_qty": {
              "sum": {
                "field": "Quantity"
              }
            }
          }
        }
      }
    }
  }
}
```

### Inventory Trend Over Time
```
GET qoh_history/_search
{
  "size": 0,
  "aggs": {
    "by_part": {
      "terms": {
        "field": "PartNumber.keyword",
        "size": 10000
      },
      "aggs": {
        "inventory_trend": {
          "date_histogram": {
            "field": "DateTimeUpdated",
            "calendar_interval": "1d",
            "min_doc_count": 0
          },
          "aggs": {
            "avg_quantity_available": {
              "avg": {
                "field": "QuantityAvailable"
              }
            }
          }
        },
        "latest_inventory": {
          "top_hits": {
            "size": 1,
            "sort": [
              {
                "DateTimeUpdated": {
                  "order": "desc"
                }
              }
            ],
            "_source": [
              "QuantityAvailable",
              "QuantityOnHand",
              "DateTimeUpdated"
            ]
          }
        }
      }
    }
  }
}
```

### Stockout Frequency Analysis                     Stockout frequency
```
GET qoh_history/_search
{
  "size": 0,
  "aggs": {
    "by_part": {
      "terms": {
        "field": "PartNumber.keyword",
        "size": 10000
      },
      "aggs": {
        "total_snapshots": {
          "value_count": {
            "field": "DateTimeUpdated"
          }
        },
        "stockout_periods": {
          "filter": {
            "range": {
              "QuantityAvailable": {
                "lte": -1
              }
            }
          }
        },
        "stockout_frequency": {
          "bucket_script": {
            "buckets_path": {
              "total": "total_snapshots",
              "stockouts": "stockout_periods._count"
            },
            "script": "params.stockouts / params.total"
          }
        },
        "filter_stockouts": {
          "bucket_selector": {
            "buckets_path": {
              "frequency": "stockout_frequency"
            },
            "script": "params.frequency > 0"
          }
        }
      }
    }
  }
}
```

## Dimension 3: Supply Chain Risk

### Lead Time Distribution and Variance
```
GET part_receipts/_search
{
  "size": 0,
  "runtime_mappings": {
    "partLeadTimeDays": {
      "type": "double",
      "script": """
        if (doc.containsKey('PartLeadTime') && !doc['PartLeadTime'].empty) {
          def value = doc['PartLeadTime'].value;
          if (value instanceof String) {
            emit(Double.parseDouble(value));
          } else {
            emit(value.doubleValue());
          }
        }
      """
    }
  },
  "aggs": {
    "by_part": {
      "terms": {
        "field": "PartNumber.keyword",
        "size": 10000
      },
      "aggs": {
        "avg_lead_time": {
          "avg": {
            "field": "partLeadTimeDays"
          }
        },
        "lead_time_stats": {
          "stats": {
            "field": "partLeadTimeDays"
          }
        },
        "by_supplier": {
          "terms": {
            "field": "Supplier.keyword",
            "size": 100
          },
          "aggs": {
            "supplier_avg_lead_time": {
              "avg": {
                "field": "partLeadTimeDays"
              }
            },
            "supplier_lead_time_variance": {
              "stats": {
                "field": "partLeadTimeDays"
              }
            }
          }
        }
      }
    },
    "lead_time_histogram": {
      "histogram": {
        "field": "partLeadTimeDays",
        "interval": 5,
        "min_doc_count": 0
      }
    }
  }
}
```

### Outstanding PO Coverage
```
GET part_receipts/_search
{
  "size": 0,
  "aggs": {
    "by_part": {
      "terms": {
        "field": "PartNumber.keyword",
        "size": 10000
      },
      "aggs": {
        "total_quantity_ordered": {
          "sum": {
            "field": "QuantityOrdered"
          }
        },
        "total_quantity_remaining": {
          "sum": {
            "field": "QuantityRemaining"
          }
        },
        "outstanding_pos": {
          "filter": {
            "range": {
              "QuantityRemaining": {
                "gt": 0
              }
            }
          },
          "aggs": {
            "po_count": {
              "value_count": {
                "field": "PONumber.keyword"
              }
            }
          }
        }
      }
    }
  }
}
```

### Days Until Next Arrival (from PurchaseOrderDetails)
```
GET sales_backorders/_search
{
  "size": 0,
  "aggs": {
    "by_part": {
      "terms": {
        "field": "PartNumber.keyword",
        "size": 10000
      },
      "aggs": {
        "parts_with_pos": {
          "filter": {
            "exists": {
              "field": "PurchaseOrderDetails"
            }
          },
          "aggs": {
            "po_details_sample": {
              "top_hits": {
                "size": 5,
                "_source": [
                  "PurchaseOrderDetails.ExpectedArrivalDates",
                  "PurchaseOrderDetails.ExpectedSupplierShipDates"
                ]
              }
            }
          }
        }
      }
    }
  }
}
```

### Supplier Reliability (On-Time Delivery Rate)
```
GET part_receipts/_search
{
  "size": 0,
  "aggs": {
    "by_supplier": {
      "terms": {
        "field": "Supplier.keyword",
        "size": 100
      },
      "aggs": {
        "total_receipts": {
          "value_count": {
            "field": "DateReceived"
          }
        },
        "avg_lead_time": {
          "avg": {
            "script": {
              "source": """
                if (doc['DateReceived'].size() > 0 && doc['DateReleased'].size() > 0) {
                  def received = doc['DateReceived'].value.toInstant().toEpochMilli();
                  def released = doc['DateReleased'].value.toInstant().toEpochMilli();
                  emit((received - released) / (1000 * 60 * 60 * 24));
                }
              """
            }
          }
        },
        "lead_time_variance": {
          "stats": {
            "script": {
              "source": """
                if (doc['DateReceived'].size() > 0 && doc['DateReleased'].size() > 0) {
                  def received = doc['DateReceived'].value.toInstant().toEpochMilli();
                  def released = doc['DateReleased'].value.toInstant().toEpochMilli();
                  emit((received - released) / (1000 * 60 * 60 * 24));
                }
              """
            }
          }
        }
      }
    }
  }
}
```

## Dimension 4: Cascading Impact Risk

### Kit Component Status (MissingComponents Analysis)
```
GET sales_backorders/_search
{
  "size": 0,
  "query": {
    "term": {
      "KitPartNumber": true
    }
  },
  "aggs": {
    "kits_with_missing_components": {
      "filter": {
        "exists": {
          "field": "LocationDetails.MissingComponents"
        }
      },
      "aggs": {
        "missing_component_parts": {
          "nested": {
            "path": "LocationDetails"
          },
          "aggs": {
            "missing_parts": {
              "nested": {
                "path": "LocationDetails.MissingComponents"
              },
              "aggs": {
                "component_frequency": {
                  "terms": {
                    "field": "LocationDetails.MissingComponents.PartNumber.keyword",
                    "size": 10000
                  },
                  "aggs": {
                    "affected_locations": {
                      "cardinality": {
                        "field": "Location.keyword"
                      }
                    }
                  }
                }
              }
            }
          }
        }
      }
    }
  }
}
```

### Number of Kits Using This Part
```
GET sales_history/_search
{
  "size": 0,
  "query": {
    "term": {
      "Type.keyword": "Kits"
    }
  },
  "aggs": {
    "by_part": {
      "terms": {
        "field": "PartNumber.keyword",
        "size": 10000
      },
      "aggs": {
        "kit_consumption": {
          "sum": {
            "field": "Quantity"
          }
        },
        "locations_using_in_kits": {
          "cardinality": {
            "field": "Location.keyword"
          }
        }
      }
    }
  }
}
```

### Component Stockout Impact on Kit Buildability
```
GET sales_backorders/_search
{
  "size": 0,
  "query": {
    "term": {
      "KitPartNumber": true
    }
  },
  "aggs": {
    "by_kit_part": {
      "terms": {
        "field": "PartNumber.keyword",
        "size": 10000
      },
      "aggs": {
        "backorder_count": {
          "value_count": {
            "field": "PartNumber.keyword"
          }
        },
        "missing_components_breakdown": {
          "nested": {
            "path": "LocationDetails"
          },
          "aggs": {
            "locations_with_missing": {
              "filter": {
                "exists": {
                  "field": "LocationDetails.MissingComponents"
                }
              },
              "aggs": {
                "missing_count": {
                  "nested": {
                    "path": "LocationDetails.MissingComponents"
                  },
                  "aggs": {
                    "unique_missing_parts": {
                      "cardinality": {
                        "field": "LocationDetails.MissingComponents.PartNumber.keyword"
                      }
                    }
                  }
                }
              }
            }
          }
        }
      }
    }
  }
}
```

## Dimension 5: Business Impact

### Revenue at Risk Distribution
```
GET sales_backorders/_search
{
  "size": 0,
  "runtime_mappings": {
    "backorder_value": {
      "type": "double",
      "script": """
        if (doc.containsKey('BackOrderDollarAmount') && !doc['BackOrderDollarAmount'].empty) {
          def value = doc['BackOrderDollarAmount'].value;
          if (value instanceof String) {
            emit(Double.parseDouble(value));
          } else {
            emit(value.doubleValue());
          }
        }
      """
    }
  },
  "aggs": {
    "by_part": {
      "terms": {
        "field": "PartNumber.keyword",
        "size": 10000
      },
      "aggs": {
        "total_revenue_at_risk": {
          "sum": {
            "field": "backorder_value"
          }
        }
      }
    },
    "revenue_distribution": {
      "histogram": {
        "field": "backorder_value",
        "interval": 5000,
        "min_doc_count": 0
      }
    }
  }
}
```

### Average Sell Price per Part
```
GET sales_backorders/_search
{
  "size": 0,
  "runtime_mappings": {
    "sell_price": {
      "type": "double",
      "script": """
        if (doc.containsKey('SellPrice') && !doc['SellPrice'].empty) {
          def value = doc['SellPrice'].value;
          if (value instanceof String) {
            emit(Double.parseDouble(value));
          } else {
            emit(value.doubleValue());
          }
        }
      """
    }
  },
  "aggs": {
    "by_part": {
      "terms": {
        "field": "PartNumber.keyword",
        "size": 10000
      },
      "aggs": {
        "avg_sell_price": {
          "avg": {
            "field": "sell_price"
          }
        },
        "price_stats": {
          "stats": {
            "field": "sell_price"
          }
        }
      }
    },
    "price_distribution": {
      "histogram": {
        "field": "sell_price",
        "interval": 50,
        "min_doc_count": 0
      }
    }
  }
}
```

### Customer Segment Impact Distribution
```
GET sales_backorders/_search
{
  "size": 0,
  "runtime_mappings": {
    "backorder_value": {
      "type": "double",
      "script": """
        if (doc.containsKey('BackOrderDollarAmount') && !doc['BackOrderDollarAmount'].empty) {
          def value = doc['BackOrderDollarAmount'].value;
          if (value instanceof String) {
            emit(Double.parseDouble(value));
          } else {
            emit(value.doubleValue());
          }
        }
      """
    }
  },
  "aggs": {
    "by_customer_type": {
      "terms": {
        "field": "CustomerType.keyword",
        "size": 10
      },
      "aggs": {
        "total_revenue_at_risk": {
          "sum": {
            "field": "backorder_value"
          }
        },
        "backorder_count": {
          "value_count": {
            "field": "PartNumber.keyword"
          }
        },
        "top_affected_parts": {
          "terms": {
            "field": "PartNumber.keyword",
            "size": 20
          },
          "aggs": {
            "part_revenue_at_risk": {
              "sum": {
                "field": "backorder_value"
              }
            }
          }
        }
      }
    }
  }
}
```

### Consumption by Customer Type Over Time
```
GET sales_history/_search
{
  "size": 0,
  "query": {
    "range": {
      "Date": {
        "gte": "now-24M/M",
        "lte": "now/M"
      }
    }
  },
  "aggs": {
    "by_customer_type": {
      "terms": {
        "field": "Type.keyword",
        "size": 10
      },
      "aggs": {
        "monthly_consumption": {
          "date_histogram": {
            "field": "Date",
            "calendar_interval": "1M",
            "min_doc_count": 0
          },
          "aggs": {
            "total_quantity": {
              "sum": {
                "field": "Quantity"
              }
            }
          }
        },
        "top_parts": {
          "terms": {
            "field": "PartNumber.keyword",
            "size": 20
          },
          "aggs": {
            "total_consumption": {
              "sum": {
                "field": "Quantity"
              }
            }
          }
        }
      }
    }
  }
}
```

## Historical Backorder Reconstruction

While `sales_backorders` only contains current point-in-time data, historical backorders can be reconstructed by combining `qoh_history` (inventory snapshots with negative `QuantityAvailable`) with `sales_history` (demand signals during stockout periods).

### Historical Stockout Periods with Backorder Quantities
```
GET qoh_history/_search
{
  "size": 0,
  "aggs": {
    "by_part": {
      "terms": {
        "field": "PartNumber.keyword",
        "size": 10000
      },
      "aggs": {
        "stockout_periods": {
          "filter": {
            "range": {
              "QuantityAvailable": {
                "lte": 0
              }
            }
          },
          "aggs": {
            "backorder_timeline": {
              "date_histogram": {
                "field": "DateTimeUpdated",
                "calendar_interval": "1d",
                "min_doc_count": 0
              },
              "aggs": {
                "avg_backorder_qty": {
                  "avg": {
                    "script": {
                      "source": """
                        if (doc['QuantityAvailable'].size() > 0) {
                          def qty = doc['QuantityAvailable'].value;
                          // Negative QuantityAvailable = backorder quantity
                          emit(qty < 0 ? Math.abs(qty) : 0);
                        }
                      """
                    }
                  }
                },
                "max_backorder_qty": {
                  "max": {
                    "script": {
                      "source": """
                        if (doc['QuantityAvailable'].size() > 0) {
                          def qty = doc['QuantityAvailable'].value;
                          emit(qty < 0 ? Math.abs(qty) : 0);
                        }
                      """
                    }
                  }
                },
                "stockout_count": {
                  "value_count": {
                    "field": "PartNumber.keyword"
                  }
                }
              }
            },
            "total_backorder_days": {
              "value_count": {
                "field": "DateTimeUpdated"
              }
            }
          }
        },
        "historical_backorder_summary": {
          "filter": {
            "range": {
              "QuantityAvailable": {
                "lte": 0
              }
            }
          },
          "aggs": {
            "avg_backorder_magnitude": {
              "avg": {
                "script": {
                  "source": """
                    if (doc['QuantityAvailable'].size() > 0) {
                      def qty = doc['QuantityAvailable'].value;
                      emit(qty < 0 ? Math.abs(qty) : 0);
                    }
                  """
                }
              }
            },
            "max_backorder_magnitude": {
              "max": {
                "script": {
                  "source": """
                    if (doc['QuantityAvailable'].size() > 0) {
                      def qty = doc['QuantityAvailable'].value;
                      emit(qty < 0 ? Math.abs(qty) : 0);
                    }
                  """
                }
              }
            }
          }
        }
      }
    }
  }
}
```

### Historical Backorder Duration Analysis
```
GET qoh_history/_search
{
  "size": 0,
  "aggs": {
    "by_part_location": {
      "terms": {
        "field": "PartNumber.keyword",
        "size": 10000
      },
      "aggs": {
        "by_location": {
          "terms": {
            "field": "LocationDetails.Location.keyword",
            "size": 50
          },
          "aggs": {
            "stockout_events": {
              "date_histogram": {
                "field": "DateTimeUpdated",
                "calendar_interval": "1d",
                "min_doc_count": 0
              },
              "aggs": {
                "is_stockout": {
                  "filter": {
                    "range": {
                      "LocationDetails.QuantityAvailable": {
                        "lte": 0
                      }
                    }
                  }
                }
              }
            }
          }
        }
      }
    }
  }
}
```

### Demand During Historical Stockout Periods
```
GET sales_history/_search
{
  "size": 0,
  "aggs": {
    "by_part": {
      "terms": {
        "field": "PartNumber.keyword",
        "size": 10000
      },
      "aggs": {
        "monthly_consumption": {
          "date_histogram": {
            "field": "Date",
            "calendar_interval": "1M",
            "min_doc_count": 0
          },
          "aggs": {
            "total_quantity": {
              "sum": {
                "field": "Quantity"
              }
            },
            "by_location": {
              "terms": {
                "field": "Location.keyword",
                "size": 50
              },
              "aggs": {
                "location_consumption": {
                  "sum": {
                    "field": "Quantity"
                  }
                }
              }
            }
          }
        }
      }
    }
  }
}
```

**Note**: To match demand with stockout periods, join this query result with `qoh_history` stockout periods by `PartNumber`, `Location`, and time period (month of `sales_history.Date` overlapping with stockout days in `qoh_history.DateTimeUpdated`).

### Historical Backorder Frequency Trend
```
GET qoh_history/_search
{
  "size": 0,
  "aggs": {
    "by_part": {
      "terms": {
        "field": "PartNumber.keyword",
        "size": 10000
      },
      "aggs": {
        "backorder_trend": {
          "date_histogram": {
            "field": "DateTimeUpdated",
            "calendar_interval": "1M",
            "min_doc_count": 0
          },
          "aggs": {
            "stockout_days": {
              "filter": {
                "range": {
                  "QuantityAvailable": {
                    "lte": 0
                  }
                }
              }
            },
            "avg_backorder_qty": {
              "avg": {
                "script": {
                  "source": """
                    if (doc['QuantityAvailable'].size() > 0) {
                      def qty = doc['QuantityAvailable'].value;
                      emit(qty < 0 ? Math.abs(qty) : 0);
                    }
                  """
                }
              }
            },
            "max_backorder_qty": {
              "max": {
                "script": {
                  "source": """
                    if (doc['QuantityAvailable'].size() > 0) {
                      def qty = doc['QuantityAvailable'].value;
                      emit(qty < 0 ? Math.abs(qty) : 0);
                    }
                  """
                }
              }
            }
          }
        }
      }
    }
  }
}
```

### Parts with Chronic Historical Backorders
```
GET qoh_history/_search
{
  "size": 0,
  "aggs": {
    "by_part": {
      "terms": {
        "field": "PartNumber.keyword",
        "size": 10000
      },
      "aggs": {
        "total_snapshots": {
          "value_count": {
            "field": "DateTimeUpdated"
          }
        },
        "stockout_snapshots": {
          "filter": {
            "range": {
              "QuantityAvailable": {
                "lte": 0
              }
            }
          }
        },
        "backorder_frequency": {
          "bucket_script": {
            "buckets_path": {
              "total": "total_snapshots",
              "stockouts": "stockout_snapshots._count"
            },
            "script": "params.stockouts / params.total"
          }
        },
        "avg_backorder_magnitude": {
          "filter": {
            "range": {
              "QuantityAvailable": {
                "lte": 0
              }
            }
          },
          "aggs": {
            "avg_magnitude": {
              "avg": {
                "script": {
                  "source": """
                    if (doc['QuantityAvailable'].size() > 0) {
                      def qty = doc['QuantityAvailable'].value;
                      emit(qty < 0 ? Math.abs(qty) : 0);
                    }
                  """
                }
              }
            }
          }
        }
      }
    },
    "chronic_backorders": {
      "bucket_selector": {
        "buckets_path": {
          "frequency": "by_part>backorder_frequency"
        },
        "script": "params.frequency > 0.1"
      }
    }
  }
}
```

**Usage Notes**:
- Negative `QuantityAvailable` values directly represent backorder quantities (unmet demand)
- Match `sales_history` monthly consumption with stockout periods to estimate backorder demand
- Use these queries to enhance Dimension 1 (Current Problem Severity) with historical context
- Historical backorder frequency can be used as a risk indicator for parts with recurring issues
