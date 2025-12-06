"""Shared configuration for Dagster assets."""

from pydantic import Field

from dagster import Config


class ElasticsearchAssetConfig(Config):
    """Configuration for Elasticsearch assets."""

    elasticsearch_host: str = Field(
        default="localhost",
        description="Elasticsearch host",
    )
    elasticsearch_port: int = Field(
        default=9200,
        description="Elasticsearch port",
    )
    elasticsearch_username: str | None = Field(
        default=None,
        description="Elasticsearch username (optional)",
    )
    elasticsearch_password: str | None = Field(
        default=None,
        description="Elasticsearch password (optional)",
    )

