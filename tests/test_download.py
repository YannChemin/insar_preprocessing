"""Tests for download module."""

import pytest
import tempfile
from pathlib import Path
from datetime import datetime
from unittest.mock import Mock, patch, AsyncMock

from insar_preprocessing.download import S1Downloader, DEMDownloader, OrbitDownloader
from insar_preprocessing.search import S1Product


class TestS1Downloader:
    """Tests for S1Downloader class."""

    def test_downloader_initialization(self):
        """Test downloader initialization."""
        downloader = S1Downloader(source='asf')
        assert downloader.source == 'asf'

    def test_invalid_source(self):
        """Test that invalid source raises error."""
        with pytest.raises(ValueError):
            S1Downloader(source='invalid')

    def test_output_path_generation(self):
        """Test that output paths are generated correctly."""
        downloader = S1Downloader()

        product = S1Product(
            product_id="S1A_IW_SLC__1SDV_20200101T060000",
            platform="S1A",
            beam_mode="IW",
            polarization="VV",
            acquisition_date=datetime(2020, 1, 1),
            relative_orbit=123,
            absolute_orbit=30001,
            download_url="https://example.com/file.zip",
            footprint="",
            size_mb=1000.0
        )

        with tempfile.TemporaryDirectory() as tmpdir:
            output_path = downloader._get_output_path(product, tmpdir)
            assert output_path.parent == Path(tmpdir)
            assert product.product_id in str(output_path)

    def test_skip_existing_files(self):
        """Test that existing files are skipped."""
        downloader = S1Downloader()

        product = S1Product(
            product_id="S1A_IW_SLC__1SDV_20200101T060000",
            platform="S1A",
            beam_mode="IW",
            polarization="VV",
            acquisition_date=datetime(2020, 1, 1),
            relative_orbit=123,
            absolute_orbit=30001,
            download_url="https://example.com/file.zip",
            footprint="",
            size_mb=1000.0
        )

        with tempfile.TemporaryDirectory() as tmpdir:
            # Create fake existing file
            existing_file = Path(tmpdir) / f"{product.product_id}.zip"
            existing_file.touch()

            should_skip = downloader._should_skip(product, tmpdir)
            assert should_skip is True


class TestDEMDownloader:
    """Tests for DEMDownloader class."""

    def test_dem_downloader_initialization(self):
        """Test DEM downloader initialization."""
        downloader = DEMDownloader(source='copernicus')
        assert downloader.source == 'copernicus'

        downloader = DEMDownloader(source='srtm')
        assert downloader.source == 'srtm'

    def test_invalid_dem_source(self):
        """Test that invalid DEM source raises error."""
        with pytest.raises(ValueError):
            DEMDownloader(source='invalid')

    def test_tile_calculation(self):
        """Test DEM tile calculation from bbox."""
        downloader = DEMDownloader()

        # Bbox spanning multiple tiles
        bbox = (-3.5, 38.2, -1.5, 39.8)
        tiles = downloader._get_tiles_for_bbox(bbox)

        # Should cover at least 2x2 tiles
        assert len(tiles) >= 4

    def test_copernicus_tile_naming(self):
        """Test Copernicus DEM tile naming convention."""
        downloader = DEMDownloader(source='copernicus')

        # Northern hemisphere, Western
        tile_name = downloader._get_copernicus_tile_name(38, -3)
        assert 'N38' in tile_name or 'n38' in tile_name.lower()
        assert 'W003' in tile_name or 'w003' in tile_name.lower()

        # Southern hemisphere, Eastern
        tile_name = downloader._get_copernicus_tile_name(-15, 25)
        assert 'S15' in tile_name or 's15' in tile_name.lower()
        assert 'E025' in tile_name or 'e025' in tile_name.lower()

    def test_srtm_tile_naming(self):
        """Test SRTM tile naming convention."""
        downloader = DEMDownloader(source='srtm')

        # SRTM uses different naming (e.g., N38W003)
        tile_name = downloader._get_srtm_tile_name(38, -3)
        assert 'N38' in tile_name
        assert 'W003' in tile_name


class TestOrbitDownloader:
    """Tests for OrbitDownloader class."""

    def test_orbit_downloader_initialization(self):
        """Test orbit downloader initialization."""
        downloader = OrbitDownloader()
        assert downloader is not None

    def test_orbit_type_selection(self):
        """Test POE vs RES orbit type selection."""
        downloader = OrbitDownloader()

        # For recent acquisitions (within 21 days), use RES
        recent_date = datetime.now()
        orbit_type = downloader._select_orbit_type(recent_date)
        assert orbit_type in ['POE', 'RES']

        # For older acquisitions, prefer POE
        old_date = datetime(2020, 1, 1)
        orbit_type = downloader._select_orbit_type(old_date)
        assert orbit_type == 'POE'

    def test_orbit_filename_parsing(self):
        """Test parsing orbit filename to extract dates."""
        downloader = OrbitDownloader()

        # Example POE orbit filename
        filename = "S1A_OPER_AUX_POEORB_OPOD_20200122T120742_V20200101T225942_20200103T005942.EOF"

        info = downloader._parse_orbit_filename(filename)
        assert info['platform'] == 'S1A'
        assert info['orbit_type'] == 'POE'
        assert info['validity_start'].year == 2020

    def test_find_orbit_for_acquisition(self):
        """Test finding correct orbit for acquisition date."""
        downloader = OrbitDownloader()

        # Mock available orbits
        orbits = [
            {
                'filename': 'S1A_OPER_AUX_POEORB_V20200101_20200103.EOF',
                'validity_start': datetime(2020, 1, 1),
                'validity_end': datetime(2020, 1, 3)
            },
            {
                'filename': 'S1A_OPER_AUX_POEORB_V20200103_20200105.EOF',
                'validity_start': datetime(2020, 1, 3),
                'validity_end': datetime(2020, 1, 5)
            }
        ]

        # Find orbit for Jan 2, 2020
        acq_date = datetime(2020, 1, 2)
        orbit = downloader._find_matching_orbit(orbits, acq_date)

        assert orbit is not None
        assert orbit['validity_start'] <= acq_date <= orbit['validity_end']


class TestDownloadRetry:
    """Tests for download retry functionality."""

    def test_retry_on_failure(self):
        """Test that downloads are retried on failure."""
        downloader = S1Downloader()

        # Verify retry settings
        assert downloader.max_retries >= 3
        assert downloader.retry_delay > 0

    @patch('insar_preprocessing.download.S1Downloader._download_file')
    def test_retry_count(self, mock_download):
        """Test that retries happen the correct number of times."""
        downloader = S1Downloader()
        downloader.max_retries = 3

        # Make download fail
        mock_download.side_effect = Exception("Connection error")

        product = S1Product(
            product_id="test",
            platform="S1A",
            beam_mode="IW",
            polarization="VV",
            acquisition_date=datetime(2020, 1, 1),
            relative_orbit=123,
            absolute_orbit=30001,
            download_url="https://example.com/file.zip",
            footprint="",
            size_mb=100.0
        )

        with tempfile.TemporaryDirectory() as tmpdir:
            with pytest.raises(Exception):
                downloader._download_with_retry(product, tmpdir)

            assert mock_download.call_count == downloader.max_retries


if __name__ == '__main__':
    pytest.main([__file__, '-v'])
