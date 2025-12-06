"""Test script to verify Elasticsearch connection configuration."""

import logging
import sys

from src.config import ElasticsearchConfig
from src.elasticsearch_client import ElasticsearchClient

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s - %(message)s",
)
LOGGER = logging.getLogger(__name__)


def test_connection() -> bool:
    """Test Elasticsearch connection.

    Returns:
        True if connection successful, False otherwise.
    """
    try:
        LOGGER.info("Testing Elasticsearch connection...")
        LOGGER.info("Reading configuration from environment variables:")
        LOGGER.info("  ELASTICSEARCH_HOST: %s", ElasticsearchConfig().host)
        LOGGER.info("  ELASTICSEARCH_PORT: %s", ElasticsearchConfig().port)
        LOGGER.info("  ELK_ES_USERNAME: %s", "***" if ElasticsearchConfig().username else "Not set")
        LOGGER.info("  ELK_ES_PASSWORD: %s", "***" if ElasticsearchConfig().password else "Not set")

        config = ElasticsearchConfig()
        client = ElasticsearchClient(config)

        # Try to ping the cluster
        if client.client.ping():
            LOGGER.info("✓ Connection successful! Elasticsearch cluster is reachable.")
            
            # Get cluster info
            info = client.client.info()
            LOGGER.info("Cluster info:")
            LOGGER.info("  Cluster name: %s", info.get("cluster_name", "unknown"))
            LOGGER.info("  Version: %s", info.get("version", {}).get("number", "unknown"))
            
            return True
        else:
            LOGGER.error("✗ Connection failed: ping returned False")
            return False

    except Exception as e:
        LOGGER.error("✗ Connection failed with error: %s", e)
        LOGGER.error("Error type: %s", type(e).__name__)
        return False


if __name__ == "__main__":
    success = test_connection()
    sys.exit(0 if success else 1)

