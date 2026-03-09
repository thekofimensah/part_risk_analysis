# Parts Risk Scoring System

A multi-dimensional scoring system that identifies and prioritizes "problem parts" based on disparate data sources from Elasticsearch/ELK stack.

## Project Structure

```
elk/
├── src/                    # Main source code
│   ├── assets/            # Dagster assets for data loading
│   ├── dimensions/         # Dimension calculation logic
│   ├── config.py          # Configuration and logging
│   ├── definitions.py     # Dagster definitions
│   └── elasticsearch_client.py  # Elasticsearch utilities
├── tests/                  # Test files
├── docs/                   # Documentation
│   ├── diagrams/          # D2 diagram files (.d2, .svg)
│   └── README_DAGSTER.md  # Dagster usage and graph structure
├── data_exploration/      # Data exploration scripts and queries
├── project_parameters/    # Project requirements and specifications
├── planing/               # Planning documents
├── requirements.txt       # Python dependencies
└── pyproject.toml         # Project configuration
```

## Quick Start

1. **Set up environment:**
   ```bash
   python3 -m venv venv
   source venv/bin/activate
   pip install -r requirements.txt
   ```

2. **Configure Elasticsearch connection:**
   ```bash
   export ELASTICSEARCH_HOST=your-host
   export ELASTICSEARCH_PORT=9200
   export ELK_ES_USERNAME=your-username  # if needed
   export ELK_ES_PASSWORD=your-password  # if needed
   ```

3. **Run tests:**
   ```bash
   python -m pytest tests/
   # Or run individual test:
   python tests/test_elasticsearch_connection.py
   ```

4. **Start Dagster UI:**
   ```bash
   dagster dev -f src/definitions.py
   ```

## Documentation

- **Dagster (graph, dimensions, run guide)**: `docs/README_DAGSTER.md`
- **Dimension details and schemas**: `src/dimensions/README.md`
- **Diagrams**: `docs/diagrams/` — current pipeline: `dimensions_current.d2` (regenerate SVG with `venv/bin/d2 docs/diagrams/dimensions_current.d2 docs/diagrams/dimensions_current.svg`)

## Development

The system is designed to be modular and iterative:
- Start with simple dimensions (e.g., "parts out of stock")
- Add complexity incrementally
- Each dimension is independently calculable

See `project_parameters/ProjectProposal.txt` for full project context.

