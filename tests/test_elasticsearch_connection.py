"""Pytest tests for Elasticsearch connection and data access.

Usage:
    # Run all tests
    pytest tests/test_elasticsearch_connection.py -v
    
    # Run with custom environment variables
    ELASTICSEARCH_HOST="https://my-deployment.es.us-central1.gcp.cloud.es.io" \\
    ELASTICSEARCH_PORT=9243 \\
    pytest tests/test_elasticsearch_connection.py -v
    
    # Run specific test
    pytest tests/test_elasticsearch_connection.py::test_ping -v
    
    # Run with venv activated
    source venv/bin/activate && pytest tests/test_elasticsearch_connection.py -v
"""

import logging
from typing import Any

import pytest

from src.elasticsearch_client import ElasticsearchClient

LOGGER = logging.getLogger(__name__)


class TestElasticsearchConfiguration:
    """Tests for Elasticsearch configuration loading."""

    def test_config_has_host(self, es_config):
        """Test that configuration has a host set."""
        assert es_config.host is not None
        assert len(es_config.host) > 0
        LOGGER.info("✓ Configuration has host: %s", es_config.host)

    def test_config_has_port(self, es_config):
        """Test that configuration has a port set."""
        assert es_config.port is not None
        assert es_config.port > 0
        assert es_config.port <= 65535
        LOGGER.info("✓ Configuration has port: %s", es_config.port)

    def test_config_to_dict(self, es_config):
        """Test that configuration can be converted to dictionary."""
        config_dict = es_config.to_dict()
        assert isinstance(config_dict, dict)
        assert "hosts" in config_dict
        assert isinstance(config_dict["hosts"], list)
        assert len(config_dict["hosts"]) > 0
        LOGGER.info("✓ Configuration can be converted to dict")


class TestElasticsearchConnection:
    """Tests for basic Elasticsearch connection."""

    def test_ping(self, es_client: ElasticsearchClient):
        """Test that we can ping the Elasticsearch server."""
        result = es_client.client.ping()
        assert result is True, "Ping should return True"
        LOGGER.info("✓ Ping successful")

    def test_cluster_health(self, es_client: ElasticsearchClient):
        """Test that we can get cluster health information."""
        health = es_client.client.cluster.health()
        
        # Elasticsearch client returns ObjectApiResponse which behaves like dict
        assert hasattr(health, "__getitem__") or isinstance(health, dict)
        assert "status" in health
        assert health["status"] in ["green", "yellow", "red"]
        assert "cluster_name" in health
        assert "number_of_nodes" in health
        
        LOGGER.info("✓ Cluster health check successful")
        LOGGER.info("  Status: %s", health.get("status"))
        LOGGER.info("  Cluster name: %s", health.get("cluster_name"))
        LOGGER.info("  Number of nodes: %s", health.get("number_of_nodes"))

    def test_cluster_info(self, es_client: ElasticsearchClient):
        """Test that we can get cluster info."""
        info = es_client.client.info()
        
        # Elasticsearch client returns ObjectApiResponse which behaves like dict
        assert hasattr(info, "__getitem__") or isinstance(info, dict)
        assert "cluster_name" in info
        assert "version" in info
        assert "number" in info["version"]
        
        LOGGER.info("✓ Cluster info check successful")
        LOGGER.info("  Cluster name: %s", info.get("cluster_name"))
        LOGGER.info("  Version: %s", info.get("version", {}).get("number"))


class TestElasticsearchIndices:
    """Tests for Elasticsearch index operations."""

    def test_list_indices(self, es_client: ElasticsearchClient):
        """Test that we can list indices."""
        indices = es_client.client.cat.indices(format="json", h="index,health,status")
        
        # Elasticsearch client returns ListApiResponse which behaves like list
        assert hasattr(indices, "__len__") or isinstance(indices, list)
        assert len(indices) > 0, "Should have at least one index"
        
        LOGGER.info("✓ List indices successful")
        LOGGER.info("  Found %d indices", len(indices))
        
        # Log first few indices
        for idx in indices[:5]:
            LOGGER.info(
                "  - %s (health: %s, status: %s)",
                idx.get("index", "unknown"),
                idx.get("health", "unknown"),
                idx.get("status", "unknown"),
            )


class TestMajorIndicesAccess:
    """Tests for accessing major project indices."""

    @pytest.mark.parametrize("index_name", [
        "qoh_history",
        "sales_backorders",
        "sales_history",
        "part_receipts",
    ])
    def test_index_exists_and_accessible(
        self, es_client: ElasticsearchClient, index_name: str
    ):
        """Test that a major index exists and is accessible."""
        # Get document count
        count_response = es_client.client.search(index=index_name, body={"size": 0})
        
        # Elasticsearch client returns ObjectApiResponse which behaves like dict
        assert hasattr(count_response, "__getitem__") or isinstance(count_response, dict)
        assert "hits" in count_response
        
        total = count_response.get("hits", {}).get("total", {})
        if isinstance(total, dict):
            count = total.get("value", 0)
        else:
            count = total
        
        assert count >= 0, f"Document count should be non-negative for {index_name}"
        
        LOGGER.info("✓ Index %s is accessible", index_name)
        LOGGER.info("  Total documents: %s", count)

    @pytest.mark.parametrize("index_name", [
        "qoh_history",
        "sales_backorders",
        "sales_history",
        "part_receipts",
    ])
    def test_index_sample_document(
        self, es_client: ElasticsearchClient, index_name: str
    ):
        """Test that we can retrieve a sample document from an index."""
        # Get a sample document
        sample_response = es_client.client.search(
            index=index_name,
            body={"size": 1},
        )
        
        # Elasticsearch client returns ObjectApiResponse which behaves like dict
        assert hasattr(sample_response, "__getitem__") or isinstance(sample_response, dict)
        assert "hits" in sample_response
        
        hits = sample_response.get("hits", {}).get("hits", [])
        
        # Index might be empty, so we just check structure
        if hits:
            sample_doc = hits[0].get("_source", {})
            assert hasattr(sample_doc, "__getitem__") or isinstance(sample_doc, dict)
            
            # Log key fields if present
            key_fields = []
            for field in ["PartNumber", "Location", "Date", "DateTimeUpdated"]:
                if field in sample_doc:
                    key_fields.append(f"{field}={sample_doc[field]}")
            
            if key_fields:
                LOGGER.info("✓ Sample document from %s", index_name)
                LOGGER.info("  Sample fields: %s", ", ".join(key_fields))
            else:
                LOGGER.info("✓ Sample document retrieved from %s (no key fields found)", index_name)
        else:
            LOGGER.info("✓ Index %s is accessible but empty", index_name)

    def test_all_major_indices_accessible(self, es_client: ElasticsearchClient):
        """Test that all major indices are accessible in one check."""
        from tests.conftest import MAJOR_INDICES
        
        accessible_indices = []
        for index_name in MAJOR_INDICES:
            try:
                response = es_client.client.search(index=index_name, body={"size": 0})
                total = response.get("hits", {}).get("total", {})
                if isinstance(total, dict):
                    count = total.get("value", 0)
                else:
                    count = total
                accessible_indices.append((index_name, count))
            except Exception as e:
                pytest.fail(f"Index {index_name} is not accessible: {e}")
        
        LOGGER.info("✓ All major indices are accessible:")
        for index_name, count in accessible_indices:
            LOGGER.info("  - %s: %s documents", index_name, count)
        
        assert len(accessible_indices) == len(MAJOR_INDICES)


class TestElasticsearchQueryCapabilities:
    """Tests for Elasticsearch query capabilities."""

    def test_can_query_with_empty_query(self, es_client: ElasticsearchClient):
        """Test that we can execute an empty query (match_all)."""
        from tests.conftest import MAJOR_INDICES
        
        # Test on first available index
        index_name = MAJOR_INDICES[0]
        
        response = es_client.client.search(
            index=index_name,
            body={"query": {"match_all": {}}, "size": 0},
        )
        
        # Elasticsearch client returns ObjectApiResponse which behaves like dict
        assert hasattr(response, "__getitem__") or isinstance(response, dict)
        assert "hits" in response
        LOGGER.info("✓ Can execute match_all query on %s", index_name)

    def test_can_query_with_size_limit(self, es_client: ElasticsearchClient):
        """Test that we can limit result size in queries."""
        from tests.conftest import MAJOR_INDICES
        
        index_name = MAJOR_INDICES[0]
        
        response = es_client.client.search(
            index=index_name,
            body={"size": 5},
        )
        
        # Elasticsearch client returns ObjectApiResponse which behaves like dict
        assert hasattr(response, "__getitem__") or isinstance(response, dict)
        hits = response.get("hits", {}).get("hits", [])
        assert len(hits) <= 5, "Should respect size limit"
        LOGGER.info("✓ Can limit query result size")


if __name__ == "__main__":
    # Allow running as script for backward compatibility
    pytest.main([__file__, "-v"])
