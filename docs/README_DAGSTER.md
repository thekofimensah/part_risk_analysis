# Dagster Graph for Parts Risk Scoring

This directory contains a Dagster graph that processes input fields from Elasticsearch indices and combines them into simple dimensions.

## Structure

- `src/assets/` - Dagster assets for data loading and dimension calculation
- `src/dimensions/` - Dimension calculation logic
- `src/elasticsearch_client.py` - Elasticsearch query utilities
- `src/config.py` - Configuration and logging setup

## Current Dimensions

### 1. Parts Out of Stock (`parts_out_of_stock`)

Identifies which parts are currently out of stock (QuantityAvailable <= 0) at any location.

**Input Fields:**
- `qoh_history.PartNumber`
- `qoh_history.LocationDetails.Location`
- `qoh_history.LocationDetails.QuantityAvailable`
- `qoh_history.LocationDetails.QuantityOnHand`

**Output:**
- DataFrame with columns: `part_number`, `location`, `quantity_available`, `quantity_on_hand`, `description`, `sku`, `datetime_updated`

## Running the Graph

1. Install dependencies:
```bash
pip install -r requirements.txt
```

2. Set environment variables for Elasticsearch connection:
```bash
export ELASTICSEARCH_HOST=your-host
export ELASTICSEARCH_PORT=9200
export ELK_ES_USERNAME=your-username  # required if authentication needed
export ELK_ES_PASSWORD=your-password  # required if authentication needed
```

3. Run Dagster UI:
```bash
dagster dev -f src/definitions.py
```

4. Materialize assets in the UI or via CLI:
```bash
dagster asset materialize -f src/definitions.py -s parts_out_of_stock
```

## Adding New Dimensions

To add a new dimension:

1. Create a calculation function in `src/dimensions/`
2. Create an asset in `src/assets/` that uses the calculation
3. Add the asset to `src/definitions.py`

Example workflow:
- Start with simple dimensions (e.g., "parts out of stock")
- Iterate by adding more complex dimensions (e.g., "PO ordering correctness")

