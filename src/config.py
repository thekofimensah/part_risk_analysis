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
    """Elasticsearch connection configuration.

    Reads credentials from environment variables:
    - ELK_ES_USERNAME: Elasticsearch username
    - ELK_ES_PASSWORD: Elasticsearch password
    """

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
            username: Username. If None, reads from ELK_ES_USERNAME env var.
            password: Password. If None, reads from ELK_ES_PASSWORD env var.
            use_ssl: Whether to use SSL. Defaults to True.
        """
        self.host = host or os.getenv("ELASTICSEARCH_HOST", "localhost")
        self.port = int(port or os.getenv("ELASTICSEARCH_PORT", "9200"))
        # Always read from environment variables if not explicitly provided
        self.username = username if username is not None else os.getenv("ELK_ES_USERNAME")
        self.password = password if password is not None else os.getenv("ELK_ES_PASSWORD")
        self.use_ssl = use_ssl

    def to_dict(self) -> dict[str, str | list[str] | tuple[str, str] | bool]:
        """Convert config to dictionary for Elasticsearch client.

        Returns:
            Configuration dictionary compatible with elasticsearch-py 8.x.
        """
        # Build URL with scheme based on SSL setting
        scheme = "https" if self.use_ssl else "http"
        url = f"{scheme}://{self.host}:{self.port}"
        
        config: dict[str, str | list[str] | tuple[str, str] | bool] = {
            "hosts": [url],
        }
        
        # SSL verification settings
        if self.use_ssl:
            # Allow disabling SSL verification via environment variable for development
            verify_certs = os.getenv("ELK_ES_VERIFY_CERTS", "true").lower() == "true"
            config["verify_certs"] = verify_certs
            if not verify_certs:
                import urllib3
                urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)
        
        if self.username and self.password:
            config["basic_auth"] = (self.username, self.password)
        
        return config

