"""Elasticsearch client utilities for querying ELK stack."""

import logging
from typing import Any, Dict, List, Optional

from elasticsearch import Elasticsearch

from src.config import ElasticsearchConfig, LOGGER

LOGGER = logging.getLogger(__name__)


class ElasticsearchClient:
    """Client for querying Elasticsearch indices."""

    def __init__(self, config: ElasticsearchConfig) -> None:
        """Initialize Elasticsearch client.

        Args:
            config: Elasticsearch configuration.
        """
        self.config = config
        self.client = Elasticsearch(**config.to_dict())
        LOGGER.info("Elasticsearch client initialized for host: %s:%d", config.host, config.port)

    def query_index(
        self,
        index_name: str,
        query: Dict[str, Any],
        size: int = 10000,
    ) -> List[Dict[str, Any]]:
        """Query an Elasticsearch index.

        Args:
            index_name: Name of the index to query.
            query: Elasticsearch query dictionary.
            size: Maximum number of documents to return. Defaults to 10000.

        Returns:
            List of document sources.

        Raises:
            Exception: If query fails.
        """
        try:
            query["size"] = size
            response = self.client.search(index=index_name, body=query)
            hits = response.get("hits", {}).get("hits", [])
            documents = [hit["_source"] for hit in hits]
            LOGGER.info(
                "Retrieved %d documents from index %s (total: %d)",
                len(documents),
                index_name,
                response.get("hits", {}).get("total", {}).get("value", 0),
            )
            return documents
        except Exception as e:
            LOGGER.error("Failed to query index %s: %s", index_name, e)
            raise

    def get_latest_inventory(
        self,
        part_number: Optional[str] = None,
        location: Optional[str] = None,
    ) -> List[Dict[str, Any]]:
        """Get latest inventory snapshots from qoh_history.

        Args:
            part_number: Optional part number filter.
            location: Optional location filter.

        Returns:
            List of inventory documents with latest DateTimeUpdated per part.
        """
        query: Dict[str, Any] = {
            "size": 0,
            "aggs": {
                "by_part": {
                    "terms": {"field": "PartNumber.keyword", "size": 10000},
                    "aggs": {
                        "latest_snapshot": {
                            "top_hits": {
                                "size": 1,
                                "sort": [{"DateTimeUpdated": {"order": "desc"}}],
                            }
                        }
                    },
                }
            },
        }

        if part_number:
            query["query"] = {"term": {"PartNumber.keyword": part_number}}

        response = self.client.search(index="qoh_history", body=query)
        buckets = response.get("aggregations", {}).get("by_part", {}).get("buckets", [])

        documents: List[Dict[str, Any]] = []
        for bucket in buckets:
            hits = bucket.get("latest_snapshot", {}).get("hits", {}).get("hits", [])
            if hits:
                doc = hits[0]["_source"]
                if location:
                    # Filter LocationDetails by location
                    location_details = doc.get("LocationDetails", [])
                    filtered_details = [
                        ld for ld in location_details if ld.get("Location") == location
                    ]
                    if filtered_details:
                        doc["LocationDetails"] = filtered_details
                        documents.append(doc)
                else:
                    documents.append(doc)

        LOGGER.info("Retrieved %d latest inventory snapshots", len(documents))
        return documents

