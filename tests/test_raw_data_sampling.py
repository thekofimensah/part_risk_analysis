"""Tests for part-number-based raw data sampling (no Elasticsearch required)."""

import tempfile
from pathlib import Path
from unittest.mock import MagicMock, patch

import polars as pl
import pytest

from src.assets.raw_data_assets import (
    PART_NUMBER_SAMPLE_FILENAME,
    RawDataDownloadConfig,
    _load_part_number_list,
)
from src.elasticsearch_client import ElasticsearchClient
from src.config import ElasticsearchConfig


class TestGetDistinctPartNumbers:
    """Unit tests for ElasticsearchClient.get_distinct_part_numbers."""

    def test_returns_sorted_deduplicated_list(self) -> None:
        """Aggregation buckets are sorted alphanumerically and deduplicated."""
        config = ElasticsearchConfig(host="localhost", port=9200)
        with patch("src.elasticsearch_client.Elasticsearch", MagicMock()):
            client = ElasticsearchClient(config)
        client.client.search.return_value = {
            "aggregations": {
                "part_numbers": {
                    "buckets": [
                        {"key": "PART3"},
                        {"key": "PART1"},
                        {"key": "PART2"},
                        {"key": "PART1"},
                    ]
                }
            }
        }
        result = client.get_distinct_part_numbers("sales_history")
        assert result == ["PART1", "PART2", "PART3"]

    def test_handles_empty_buckets(self) -> None:
        """Empty aggregation returns empty list."""
        config = ElasticsearchConfig(host="localhost", port=9200)
        with patch("src.elasticsearch_client.Elasticsearch", MagicMock()):
            client = ElasticsearchClient(config)
        client.client.search.return_value = {
            "aggregations": {"part_numbers": {"buckets": []}}
        }
        result = client.get_distinct_part_numbers("sales_history")
        assert result == []


class TestLoadPartNumberList:
    """Tests for _load_part_number_list."""

    def test_loads_part_numbers_from_parquet(self) -> None:
        """Loads PartNumber column from part_number_sample.parquet."""
        with tempfile.TemporaryDirectory() as tmpdir:
            path = Path(tmpdir) / PART_NUMBER_SAMPLE_FILENAME
            pl.DataFrame({"PartNumber": ["A", "B", "C"]}).write_parquet(path)
            out = _load_part_number_list(tmpdir)
        assert out == ["A", "B", "C"]

    def test_raises_when_file_missing(self) -> None:
        """Raises FileNotFoundError when part_number_sample.parquet is missing."""
        with tempfile.TemporaryDirectory() as tmpdir:
            with pytest.raises(FileNotFoundError) as exc_info:
                _load_part_number_list(tmpdir)
        assert "part_number_sample" in str(exc_info.value).lower()
        assert "Materialize raw_part_number_sample" in str(exc_info.value)

    def test_raises_when_partnumber_column_missing(self) -> None:
        """Raises ValueError when Parquet has no PartNumber column."""
        with tempfile.TemporaryDirectory() as tmpdir:
            path = Path(tmpdir) / PART_NUMBER_SAMPLE_FILENAME
            pl.DataFrame({"Other": [1, 2]}).write_parquet(path)
            with pytest.raises(ValueError) as exc_info:
                _load_part_number_list(tmpdir)
        assert "PartNumber" in str(exc_info.value)


class TestRawDataDownloadConfig:
    """Tests for RawDataDownloadConfig defaults and schema."""

    def test_defaults(self) -> None:
        """Config has expected defaults for part-number sampling."""
        cfg = RawDataDownloadConfig()
        assert cfg.seed_index == "sales_history"
        assert cfg.target_part_count == 1000
        assert cfg.output_dir == "data/raw"
        assert cfg.scroll_size == 10000
        assert "PartNumber.keyword" in cfg.part_number_field

    def test_model_dump_includes_sampling_fields(self) -> None:
        """model_dump() includes seed_index and target_part_count for run_config."""
        cfg = RawDataDownloadConfig(
            seed_index="qoh_history",
            target_part_count=500,
        )
        d = cfg.model_dump()
        assert d["seed_index"] == "qoh_history"
        assert d["target_part_count"] == 500
