"""Tests for converter module."""

import pytest
import tempfile
import numpy as np
from pathlib import Path
from unittest.mock import Mock, patch

from insar_preprocessing.converter import SLCConverter


class TestSLCConverter:
    """Tests for SLCConverter class."""

    def test_converter_initialization(self):
        """Test converter initialization."""
        converter = SLCConverter()
        assert converter is not None

    def test_output_type_options(self):
        """Test available output type options."""
        converter = SLCConverter()

        # Should support at least GeoTIFF
        assert 'geotiff' in converter.supported_formats

    def test_detect_isce2_format(self):
        """Test detection of ISCE2 file format."""
        converter = SLCConverter()

        # ISCE2 uses XML metadata files
        with tempfile.TemporaryDirectory() as tmpdir:
            # Create mock ISCE2 structure
            slc_file = Path(tmpdir) / "20200101.slc"
            xml_file = Path(tmpdir) / "20200101.slc.xml"

            slc_file.touch()
            xml_file.write_text("""<?xml version="1.0"?>
<imageFile>
    <property name="WIDTH">10000</property>
    <property name="LENGTH">15000</property>
    <property name="DATA_TYPE">CFLOAT</property>
</imageFile>
""")

            format_info = converter._detect_format(slc_file)
            assert format_info['has_xml'] is True

    def test_parse_isce2_xml(self):
        """Test parsing ISCE2 XML metadata."""
        converter = SLCConverter()

        xml_content = """<?xml version="1.0" encoding="UTF-8"?>
<imageFile>
    <property name="WIDTH">
        <value>10000</value>
    </property>
    <property name="LENGTH">
        <value>15000</value>
    </property>
    <property name="DATA_TYPE">
        <value>CFLOAT</value>
    </property>
    <property name="BYTE_ORDER">
        <value>l</value>
    </property>
    <property name="FIRST_LATITUDE">
        <value>39.5</value>
    </property>
    <property name="FIRST_LONGITUDE">
        <value>-3.5</value>
    </property>
</imageFile>
"""

        with tempfile.NamedTemporaryFile(mode='w', suffix='.xml', delete=False) as f:
            f.write(xml_content)
            xml_path = f.name

        try:
            metadata = converter._parse_xml(xml_path)
            assert metadata['width'] == 10000
            assert metadata['length'] == 15000
            assert metadata['data_type'] == 'CFLOAT'
        finally:
            Path(xml_path).unlink()

    def test_complex_to_amplitude(self):
        """Test converting complex SLC to amplitude."""
        converter = SLCConverter()

        # Create complex array
        real = np.random.randn(100, 100).astype(np.float32)
        imag = np.random.randn(100, 100).astype(np.float32)
        complex_slc = real + 1j * imag

        amplitude = converter._complex_to_amplitude(complex_slc)

        expected = np.abs(complex_slc)
        np.testing.assert_array_almost_equal(amplitude, expected)

    def test_complex_to_phase(self):
        """Test converting complex SLC to phase."""
        converter = SLCConverter()

        # Create complex array
        real = np.random.randn(100, 100).astype(np.float32)
        imag = np.random.randn(100, 100).astype(np.float32)
        complex_slc = real + 1j * imag

        phase = converter._complex_to_phase(complex_slc)

        expected = np.angle(complex_slc)
        np.testing.assert_array_almost_equal(phase, expected)

    def test_multilooking(self):
        """Test multi-looking operation."""
        converter = SLCConverter()

        # Create test data
        data = np.random.randn(100, 100).astype(np.float32)

        # Multi-look with 5x5 window
        multilooked = converter._multilook(data, looks_azimuth=5, looks_range=5)

        assert multilooked.shape == (20, 20)

    def test_multilook_complex(self):
        """Test multi-looking preserves complex coherence."""
        converter = SLCConverter()

        # Create coherent complex signal
        x = np.arange(100).reshape(10, 10)
        y = np.arange(100).reshape(10, 10)
        phase = 0.5 * x + 0.3 * y
        complex_data = np.exp(1j * phase)

        # Multi-look
        multilooked = converter._multilook_complex(complex_data, 2, 2)

        # Should have reduced dimensions
        assert multilooked.shape == (5, 5)


class TestGeoTIFFOutput:
    """Tests for GeoTIFF output functionality."""

    def test_geotiff_metadata(self):
        """Test that GeoTIFF includes proper metadata."""
        converter = SLCConverter()

        with tempfile.TemporaryDirectory() as tmpdir:
            # Create test data
            data = np.random.randn(100, 100).astype(np.float32)

            output_path = Path(tmpdir) / "test.tif"

            # Mock geo-transform
            geotransform = (-3.0, 0.0001, 0, 39.0, 0, -0.0001)
            projection = 'EPSG:4326'

            converter._write_geotiff(
                output_path, data,
                geotransform=geotransform,
                projection=projection
            )

            assert output_path.exists()

    @patch('osgeo.gdal')
    def test_gdal_driver_selection(self, mock_gdal):
        """Test GDAL driver selection for GeoTIFF."""
        converter = SLCConverter()

        # Verify GTiff driver is used
        mock_driver = Mock()
        mock_gdal.GetDriverByName.return_value = mock_driver

        converter._get_geotiff_driver()

        mock_gdal.GetDriverByName.assert_called_with('GTiff')


class TestBatchConversion:
    """Tests for batch conversion functionality."""

    def test_find_slc_files(self):
        """Test finding SLC files in directory."""
        converter = SLCConverter()

        with tempfile.TemporaryDirectory() as tmpdir:
            # Create mock ISCE2 directory structure
            merged_dir = Path(tmpdir) / "merged" / "SLC"
            merged_dir.mkdir(parents=True)

            dates = ['20200101', '20200113', '20200125']
            for date in dates:
                date_dir = merged_dir / date
                date_dir.mkdir()
                (date_dir / f"{date}.slc.full").touch()
                (date_dir / f"{date}.slc.full.xml").touch()

            slc_files = converter._find_slc_files(tmpdir)

            assert len(slc_files) == 3

    def test_date_extraction_from_path(self):
        """Test extracting acquisition date from file path."""
        converter = SLCConverter()

        test_paths = [
            "/path/to/20200101/20200101.slc",
            "/path/to/SLC/20200113/20200113.slc.full",
            "/path/20200125_slc.tif"
        ]

        for path in test_paths:
            date = converter._extract_date_from_path(path)
            assert date is not None
            assert len(date) == 8


if __name__ == '__main__':
    pytest.main([__file__, '-v'])
