"""Pytest configuration and shared fixtures for Elasticsearch tests."""

import logging
from typing import Generator

import pytest

from src.config import ElasticsearchConfig
from src.elasticsearch_client import ElasticsearchClient

# Configure logging for tests
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s - %(message)s",
)
LOGGER = logging.getLogger(__name__)


@pytest.fixture(scope="session")
def es_config() -> ElasticsearchConfig:
    """Create Elasticsearch configuration from environment variables.
    
    Returns:
        ElasticsearchConfig instance.
    """
    config = ElasticsearchConfig()
    LOGGER.info("Elasticsearch configuration:")
    LOGGER.info("  Host: %s", config.host)
    LOGGER.info("  Port: %s", config.port)
    LOGGER.info("  Username: %s", "***" if config.username else "Not set")
    LOGGER.info("  Password: %s", "***" if config.password else "Not set")
    return config


@pytest.fixture(scope="session")
def es_client(es_config: ElasticsearchConfig) -> Generator[ElasticsearchClient, None, None]:
    """Create and yield an Elasticsearch client.
    
    Args:
        es_config: Elasticsearch configuration fixture.
        
    Yields:
        ElasticsearchClient instance.
    """
    client = ElasticsearchClient(es_config)
    yield client
    # Cleanup if needed (client doesn't need explicit cleanup)


# Major indices used in this project
MAJOR_INDICES = [
    "qoh_history",
    "sales_backorders",
    "sales_history",
    "part_receipts",
]
