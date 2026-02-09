"""Elasticsearch client utilities for querying ELK stack."""

import logging
from typing import Any, Dict, Iterator, List, Optional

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

    def scroll_index(
        self,
        index_name: str,
        query: Dict[str, Any],
        max_documents: int = 100000,
        scroll_size: int = 1000,
        scroll_timeout: str = "5m",
    ) -> List[Dict[str, Any]]:
        """Scroll through an Elasticsearch index to retrieve large datasets.
        
        Uses the scroll API for efficient retrieval of large numbers of documents.

        Args:
            index_name: Name of the index to query.
            query: Elasticsearch query dictionary.
            max_documents: Maximum number of documents to retrieve. Defaults to 100000.
            scroll_size: Number of documents per scroll batch. Defaults to 1000.
            scroll_timeout: Time to keep scroll context alive. Defaults to "5m".

        Returns:
            List of document sources.
            
        Raises:
            Exception: If scroll fails.
        """
        try:
            documents: List[Dict[str, Any]] = []
            
            # Initial search with scroll
            query["size"] = scroll_size
            response = self.client.search(
                index=index_name,
                body=query,
                scroll=scroll_timeout,
            )
            
            scroll_id = response.get("_scroll_id")
            hits = response.get("hits", {}).get("hits", [])
            total = response.get("hits", {}).get("total", {})
            if isinstance(total, dict):
                total_count = total.get("value", 0)
            else:
                total_count = total
            
            LOGGER.info(
                "Starting scroll for index %s (total: %d, max: %d)",
                index_name,
                total_count,
                max_documents,
            )
            
            # Process first batch
            for hit in hits:
                if len(documents) >= max_documents:
                    break
                documents.append(hit["_source"])
            
            # Continue scrolling
            while scroll_id and len(documents) < max_documents:
                response = self.client.scroll(
                    scroll_id=scroll_id,
                    scroll=scroll_timeout,
                )
                
                scroll_id = response.get("_scroll_id")
                hits = response.get("hits", {}).get("hits", [])
                
                if not hits:
                    break
                
                for hit in hits:
                    if len(documents) >= max_documents:
                        break
                    documents.append(hit["_source"])
                
                if len(documents) % 10000 == 0:
                    LOGGER.info("Retrieved %d documents so far...", len(documents))
            
            # Clear scroll context
            if scroll_id:
                try:
                    self.client.clear_scroll(scroll_id=scroll_id)
                except Exception:
                    pass  # Ignore errors when clearing scroll
            
            LOGGER.info(
                "Retrieved %d documents from index %s (requested max: %d)",
                len(documents),
                index_name,
                max_documents,
            )
            return documents
        except Exception as e:
            LOGGER.error("Failed to scroll index %s: %s", index_name, e)
            raise

    def scroll_index_yield_batches(
        self,
        index_name: str,
        query: Dict[str, Any],
        scroll_size: int = 10000,
        batch_size: int = 50000,
        scroll_timeout: str = "5m",
    ) -> Iterator[List[Dict[str, Any]]]:
        """Scroll through an index and yield batches of document sources.

        Use for full-index dump without loading the entire index into memory.
        Yields lists of _source dicts; each yield has at most batch_size docs.
        """
        try:
            body = {**query, "size": scroll_size}
            response = self.client.search(
                index=index_name,
                body=body,
                scroll=scroll_timeout,
            )
            scroll_id = response.get("_scroll_id")
            hits = response.get("hits", {}).get("hits", [])
            total = response.get("hits", {}).get("total", {})
            total_count = total.get("value", 0) if isinstance(total, dict) else total
            LOGGER.info(
                "Starting full scroll for index %s (total: %d), batch_size=%d",
                index_name,
                total_count,
                batch_size,
            )
            batch: List[Dict[str, Any]] = []
            while True:
                for hit in hits:
                    batch.append(hit["_source"])
                    if len(batch) >= batch_size:
                        yield batch
                        batch = []
                if not scroll_id or not hits:
                    break
                response = self.client.scroll(
                    scroll_id=scroll_id,
                    scroll=scroll_timeout,
                )
                scroll_id = response.get("_scroll_id")
                hits = response.get("hits", {}).get("hits", [])
                if len(batch) > 0 and (not hits or len(batch) >= batch_size):
                    if batch:
                        yield batch
                        batch = []
            if batch:
                yield batch
            if scroll_id:
                try:
                    self.client.clear_scroll(scroll_id=scroll_id)
                except Exception:
                    pass
        except Exception as e:
            LOGGER.error("Failed to scroll index %s: %s", index_name, e)
            raise

    def get_distinct_part_numbers(
        self,
        index_name: str,
        part_number_field: str = "PartNumber.keyword",
        terms_size: int = 65535,
    ) -> List[str]:
        """Collect distinct part numbers from an index via terms aggregation.

        Part numbers are sorted alphanumerically so a delimiter (e.g. first N)
        yields a stable, comparable subset across runs.
        Capped at terms_size (default 65535). Use get_all_distinct_part_numbers
        for unbounded collection via composite aggregation.

        Args:
            index_name: Index to aggregate (e.g. sales_history, qoh_history).
            part_number_field: ES field used for terms agg. Use .keyword for text.
            terms_size: Max buckets returned by the terms aggregation.

        Returns:
            Sorted list of distinct part number strings.
        """
        try:
            body: Dict[str, Any] = {
                "size": 0,
                "aggs": {
                    "part_numbers": {
                        "terms": {"field": part_number_field, "size": terms_size}
                    }
                },
            }
            response = self.client.search(index=index_name, body=body)
            buckets = (
                response.get("aggregations", {})
                .get("part_numbers", {})
                .get("buckets", [])
            )
            part_numbers = sorted({str(b["key"]) for b in buckets})
            LOGGER.info(
                "Collected %d distinct part numbers from %s",
                len(part_numbers),
                index_name,
            )
            return part_numbers
        except Exception as e:
            LOGGER.error(
                "Failed to get distinct part numbers from %s: %s",
                index_name,
                e,
            )
            raise

    def get_all_distinct_part_numbers(
        self,
        index_name: str,
        part_number_field: str = "PartNumber.keyword",
        composite_size: int = 10000,
    ) -> List[str]:
        """Collect all distinct part numbers via composite aggregation (no size limit).

        Paginates through composite aggregation to return every distinct part number.
        Use this when the index may have more part numbers than terms agg allows.

        Args:
            index_name: Index to aggregate (e.g. sales_history, qoh_history).
            part_number_field: ES field. Use .keyword for text.
            composite_size: Buckets per composite request (default 10000).

        Returns:
            Sorted list of all distinct part number strings.
        """
        try:
            part_numbers: List[str] = []
            after_key: Optional[Dict[str, Any]] = None
            while True:
                body: Dict[str, Any] = {
                    "size": 0,
                    "aggs": {
                        "part_numbers": {
                            "composite": {
                                "size": composite_size,
                                "sources": [
                                    {"part_num": {"terms": {"field": part_number_field}}}
                                ],
                            }
                        }
                    },
                }
                if after_key is not None:
                    body["aggs"]["part_numbers"]["composite"]["after"] = after_key
                response = self.client.search(index=index_name, body=body)
                agg = response.get("aggregations", {}).get("part_numbers", {})
                buckets = agg.get("buckets", [])
                after_key = agg.get("after_key")
                for b in buckets:
                    part_numbers.append(str(b["key"]["part_num"]))
                if not buckets or after_key is None:
                    break
            result = sorted(part_numbers)
            LOGGER.info(
                "Collected %d distinct part numbers from %s (composite pagination)",
                len(result),
                index_name,
            )
            return result
        except Exception as e:
            LOGGER.error(
                "Failed to get all distinct part numbers from %s: %s",
                index_name,
                e,
            )
            raise
