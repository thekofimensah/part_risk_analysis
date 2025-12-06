"""Configuration and logging setup."""

import logging
import os
from typing import Optional

LOGGER = logging.getLogger(__name__)
if not LOGGER.handlers:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s - %(message)s",
    )


class ElasticsearchConfig:
    """Elasticsearch connection configuration."""

    def __init__(
        self,
        host: Optional[str] = None,
        port: Optional[int] = None,
        username: Optional[str] = None,
        password: Optional[str] = None,
        use_ssl: bool = True,
    ) -> None:
        """Initialize Elasticsearch configuration.

        Args:
            host: Elasticsearch host. Defaults to env var ELASTICSEARCH_HOST.
            port: Elasticsearch port. Defaults to env var ELASTICSEARCH_PORT or 9200.
            username: Username. Defaults to env var ELASTICSEARCH_USERNAME.
            password: Password. Defaults to env var ELASTICSEARCH_PASSWORD.
            use_ssl: Whether to use SSL. Defaults to True.
        """
        self.host = host or os.getenv("ELASTICSEARCH_HOST", "localhost")
        self.port = int(port or os.getenv("ELASTICSEARCH_PORT", "9200"))
        self.username = username or os.getenv("ELASTICSEARCH_USERNAME")
        self.password = password or os.getenv("ELASTICSEARCH_PASSWORD")
        self.use_ssl = use_ssl

    def to_dict(self) -> dict[str, str | int | bool]:
        """Convert config to dictionary for Elasticsearch client."""
        config: dict[str, str | int | bool] = {
            "hosts": [{"host": self.host, "port": self.port}],
            "use_ssl": self.use_ssl,
        }
        if self.username and self.password:
            config["http_auth"] = (self.username, self.password)
        return config

