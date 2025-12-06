# Elasticsearch Index Mappings

This directory contains the actual Elasticsearch index mappings retrieved from the cluster.

## Purpose

These mappings document the exact field types and structure as defined in Elasticsearch. Use these to:
- Understand field types (text, keyword, nested, long, date, etc.)
- Verify if fields support nested aggregations
- Check for `.keyword` sub-fields on text fields
- Understand nested object structures

## Files

- `qoh_history.json` - Mapping for the qoh_history index
- `sales_backorders.json` - Mapping for the sales_backorders index
- `sales_history.json` - Mapping for the sales_history index
- `part_receipts.json` - Mapping for the part_receipts index

## Usage

To retrieve a mapping from Elasticsearch:

```bash
# Using curl
curl -X GET "http://your-host:9200/index_name/_mapping?pretty" > index_name.json

# Using Kibana Dev Tools
GET index_name/_mapping
```

## Notes

- Mappings may change over time - keep these files updated
- Use these mappings to verify documentation accuracy
- Nested types require nested aggregations for proper querying

## Key Findings

### Field Type Differences

- **qoh_history.LocationDetails**: Nested type - use nested aggregations
- **sales_backorders.LocationDetails**: NOT nested (regular object/array) - use direct field access
- **BackOrderDollarAmount** (sales_backorders): Stored as `text` (may require parsing for numeric operations)
- **SellPrice** (sales_backorders): Stored as `text` (may require parsing for numeric operations)
- **PartLeadTime** (part_receipts): Stored as `long` (numeric, not string)
- **SupplierLeadTime** (part_receipts): Stored as `long` (numeric, may be empty)
- **OrderFillRate** (sales_backorders): Stored as `float` (numeric)
- All quantity fields: Stored as `long` (not `integer`)

