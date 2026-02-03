"""Tests for search module."""

import pytest
from datetime import datetime
from unittest.mock import Mock, patch

from insar_preprocessing.search import S1Searcher, S1Product


class TestS1Product:
    """Tests for S1Product dataclass."""

    def test_product_creation(self):
        """Test creating an S1Product."""
        product = S1Product(
            product_id="S1A_IW_SLC__1SDV_20200101T060000_20200101T060030_030001_036F00_1234",
            platform="S1A",
            beam_mode="IW",
            polarization="VV+VH",
            acquisition_date=datetime(2020, 1, 1, 6, 0, 0),
            relative_orbit=123,
            absolute_orbit=30001,
            download_url="https://example.com/download",
            footprint="POLYGON((-3 38, -2 38, -2 39, -3 39, -3 38))",
            size_mb=4500.0
        )

        assert product.product_id.startswith("S1A_IW_SLC")
        assert product.platform == "S1A"
        assert product.size_mb == 4500.0

    def test_product_to_dict(self):
        """Test S1Product to dictionary conversion."""
        product = S1Product(
            product_id="test_product",
            platform="S1A",
            beam_mode="IW",
            polarization="VV",
            acquisition_date=datetime(2020, 1, 1),
            relative_orbit=123,
            absolute_orbit=30001,
            download_url="https://example.com",
            footprint="POLYGON((0 0, 1 0, 1 1, 0 1, 0 0))",
            size_mb=1000.0
        )

        d = product.to_dict()
        assert d['product_id'] == "test_product"
        assert d['platform'] == "S1A"
        assert 'acquisition_date' in d


class TestS1Searcher:
    """Tests for S1Searcher class."""

    def test_searcher_initialization(self):
        """Test searcher initialization with default source."""
        searcher = S1Searcher()
        assert searcher.source in ['asf', 'copernicus']

    def test_searcher_with_source(self):
        """Test searcher initialization with specific source."""
        searcher = S1Searcher(source='asf')
        assert searcher.source == 'asf'

        searcher = S1Searcher(source='copernicus')
        assert searcher.source == 'copernicus'

    def test_invalid_source(self):
        """Test that invalid source raises error."""
        with pytest.raises(ValueError):
            S1Searcher(source='invalid_source')

    def test_bbox_validation(self):
        """Test bounding box validation."""
        searcher = S1Searcher()

        # Valid bbox
        bbox = (-3.0, 38.0, -2.0, 39.0)
        assert searcher._validate_bbox(bbox) is True

        # Invalid bbox (west > east)
        with pytest.raises(ValueError):
            searcher._validate_bbox((2.0, 38.0, -2.0, 39.0))

        # Invalid bbox (south > north)
        with pytest.raises(ValueError):
            searcher._validate_bbox((-3.0, 40.0, -2.0, 39.0))

    def test_date_parsing(self):
        """Test date string parsing."""
        searcher = S1Searcher()

        # String format
        date = searcher._parse_date('2020-01-01')
        assert date.year == 2020
        assert date.month == 1
        assert date.day == 1

        # datetime object
        dt = datetime(2020, 6, 15)
        date = searcher._parse_date(dt)
        assert date == dt

    @patch('insar_preprocessing.search.S1Searcher._search_asf')
    def test_search_calls_asf(self, mock_asf_search):
        """Test that search calls ASF backend."""
        mock_asf_search.return_value = []

        searcher = S1Searcher(source='asf')
        results = searcher.search(
            bbox=(-3.0, 38.0, -2.0, 39.0),
            start_date='2020-01-01',
            end_date='2020-12-31'
        )

        mock_asf_search.assert_called_once()

    def test_filter_by_orbit(self):
        """Test filtering results by relative orbit."""
        products = [
            S1Product(
                product_id=f"product_{i}",
                platform="S1A",
                beam_mode="IW",
                polarization="VV",
                acquisition_date=datetime(2020, 1, i+1),
                relative_orbit=123 if i % 2 == 0 else 45,
                absolute_orbit=30000 + i,
                download_url="https://example.com",
                footprint="",
                size_mb=1000.0
            )
            for i in range(10)
        ]

        searcher = S1Searcher()
        filtered = searcher._filter_by_orbit(products, relative_orbit=123)

        assert len(filtered) == 5
        assert all(p.relative_orbit == 123 for p in filtered)


class TestSearchFilters:
    """Tests for search filter functionality."""

    def test_platform_filter(self):
        """Test filtering by platform."""
        searcher = S1Searcher()

        products = [
            S1Product(
                product_id=f"S1{p}_product",
                platform=f"S1{p}",
                beam_mode="IW",
                polarization="VV",
                acquisition_date=datetime(2020, 1, 1),
                relative_orbit=123,
                absolute_orbit=30001,
                download_url="",
                footprint="",
                size_mb=1000.0
            )
            for p in ['A', 'A', 'B', 'B', 'A']
        ]

        filtered = [p for p in products if p.platform == 'S1A']
        assert len(filtered) == 3

    def test_polarization_filter(self):
        """Test filtering by polarization."""
        searcher = S1Searcher()

        products = [
            S1Product(
                product_id=f"product_{pol}",
                platform="S1A",
                beam_mode="IW",
                polarization=pol,
                acquisition_date=datetime(2020, 1, 1),
                relative_orbit=123,
                absolute_orbit=30001,
                download_url="",
                footprint="",
                size_mb=1000.0
            )
            for pol in ['VV', 'VH', 'VV+VH', 'HH', 'HV']
        ]

        vv_products = [p for p in products if 'VV' in p.polarization]
        assert len(vv_products) == 2


if __name__ == '__main__':
    pytest.main([__file__, '-v'])
