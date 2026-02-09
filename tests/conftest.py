"""Pytest configuration and shared fixtures for Elasticsearch tests."""

import logging
from concurrent.futures import ThreadPoolExecutor, TimeoutError as FuturesTimeoutError
from typing import Generator

import pytest

from src.config import ElasticsearchConfig
from src.elasticsearch_client import ElasticsearchClient

# Short timeout for connectivity check so we skip quickly when deployment is down
ES_PING_TIMEOUT_SECONDS = 8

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
    
    Skips all ES connection tests when the cluster is unreachable
    (e.g. deployment killed, network down). No failure in that case.
    
    Args:
        es_config: Elasticsearch configuration fixture.
        
    Yields:
        ElasticsearchClient instance.
    """
    client = ElasticsearchClient(es_config)
    try:
        with ThreadPoolExecutor(max_workers=1) as pool:
            fut = pool.submit(client.client.ping)
            try:
                ok = fut.result(timeout=ES_PING_TIMEOUT_SECONDS)
            except FuturesTimeoutError:
                pytest.skip(
                    "Elasticsearch unreachable (ping timeout). Deployment may be down."
                )
        if not ok:
            pytest.skip("Elasticsearch ping returned False; deployment may be down")
    except Exception as e:
        pytest.skip(f"Elasticsearch unreachable: {e}. Deployment may be down.")
    yield client
    # Cleanup if needed (client doesn't need explicit cleanup)


# Major indices used in this project
MAJOR_INDICES = [
    "qoh_history",
    "sales_backorders",
    "sales_history",
    "part_receipts",
]
