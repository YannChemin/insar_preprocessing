"""
SLC format converter module.

Converts ISCE2 co-registered SLC output to GeoTIFF format
for use with the soil moisture retrieval pipeline.
"""

import os
import logging
import numpy as np
from typing import List, Optional, Dict, Any, Tuple
from pathlib import Path
from datetime import datetime

logger = logging.getLogger(__name__)

try:
    from osgeo import gdal, osr
    gdal.UseExceptions()
except ImportError:
    raise ImportError("GDAL is required. Install with: pip install GDAL")


class SLCConverter:
    """
    Convert ISCE2 SLC data to GeoTIFF format.

    Handles conversion from ISCE2's binary formats to geocoded
    GeoTIFF files suitable for soil moisture processing.

    Example:
        >>> converter = SLCConverter()
        >>> converter.to_geotiff('./coregistered', './geotiff_stack')
    """

    def __init__(
        self,
        output_crs: str = 'EPSG:4326',
        pixel_spacing: Optional[float] = None
    ):
        """
        Initialize converter.

        Args:
            output_crs: Output coordinate reference system
            pixel_spacing: Output pixel spacing in CRS units (auto if None)
        """
        self.output_crs = output_crs
        self.pixel_spacing = pixel_spacing

    def to_geotiff(
        self,
        isce2_dir: str,
        output_dir: str,
        geocode: bool = True,
        compress: str = 'LZW',
        include_coherence: bool = False
    ) -> List[str]:
        """
        Convert ISCE2 stack to GeoTIFF files.

        Args:
            isce2_dir: ISCE2 working directory
            output_dir: Output directory for GeoTIFFs
            geocode: Apply geocoding transformation
            compress: Compression algorithm
            include_coherence: Also convert coherence files

        Returns:
            List of created GeoTIFF paths
        """
        os.makedirs(output_dir, exist_ok=True)

        # Find SLC files in ISCE2 output
        slc_files = self._find_isce2_slcs(isce2_dir)

        if not slc_files:
            raise ValueError(f"No SLC files found in {isce2_dir}")

        logger.info(f"Found {len(slc_files)} SLC files to convert")

        # Get geocoding transform if available
        geo_transform = None
        if geocode:
            geo_transform = self._get_geocoding_transform(isce2_dir)

        # Convert each SLC
        output_files = []

        for slc_info in slc_files:
            try:
                output_path = self._convert_slc(
                    slc_info,
                    output_dir,
                    geo_transform,
                    compress
                )
                output_files.append(output_path)
                logger.info(f"Converted: {os.path.basename(output_path)}")

            except Exception as e:
                logger.error(f"Failed to convert {slc_info['date']}: {e}")

        logger.info(f"Converted {len(output_files)} SLC files")

        return output_files

    def _find_isce2_slcs(self, isce2_dir: str) -> List[Dict[str, Any]]:
        """Find SLC files in ISCE2 output structure."""
        slc_files = []

        # Check for merged SLC directory (standard ISCE2 stack output)
        merged_slc_dir = os.path.join(isce2_dir, 'merged', 'SLC')

        if os.path.exists(merged_slc_dir):
            for date_dir in sorted(os.listdir(merged_slc_dir)):
                date_path = os.path.join(merged_slc_dir, date_dir)

                if os.path.isdir(date_path):
                    # Look for SLC file
                    for ext in ['.slc.full', '.slc', '.full']:
                        slc_file = os.path.join(date_path, f'{date_dir}{ext}')
                        if os.path.exists(slc_file):
                            slc_files.append({
                                'date': date_dir,
                                'path': slc_file,
                                'xml': slc_file + '.xml' if os.path.exists(slc_file + '.xml') else None,
                                'vrt': slc_file + '.vrt' if os.path.exists(slc_file + '.vrt') else None,
                            })
                            break

        # Also check for coreg_secondaries directory
        coreg_dir = os.path.join(isce2_dir, 'coreg_secondaries')

        if os.path.exists(coreg_dir):
            for date_dir in sorted(os.listdir(coreg_dir)):
                date_path = os.path.join(coreg_dir, date_dir)

                if os.path.isdir(date_path):
                    slc_file = os.path.join(date_path, 'fine_coreg.slc.full')
                    if os.path.exists(slc_file):
                        slc_files.append({
                            'date': date_dir,
                            'path': slc_file,
                            'xml': slc_file + '.xml',
                            'vrt': slc_file + '.vrt',
                        })

        return slc_files

    def _get_geocoding_transform(
        self,
        isce2_dir: str
    ) -> Optional[Dict[str, Any]]:
        """
        Get geocoding transformation from ISCE2 products.

        Looks for lat/lon files or geocoding LUTs.
        """
        # Check for geom_reference directory
        geom_dir = os.path.join(isce2_dir, 'geom_reference')

        if os.path.exists(geom_dir):
            lat_file = os.path.join(geom_dir, 'lat.rdr.full')
            lon_file = os.path.join(geom_dir, 'lon.rdr.full')

            if os.path.exists(lat_file) and os.path.exists(lon_file):
                return {
                    'type': 'lut',
                    'lat_file': lat_file,
                    'lon_file': lon_file,
                }

        # Check for geocoded products
        geocoded_dir = os.path.join(isce2_dir, 'merged', 'geom_reference')

        if os.path.exists(geocoded_dir):
            for f in ['lat.rdr.full.geo', 'lat.rdr.geo']:
                lat_geo = os.path.join(geocoded_dir, f)
                if os.path.exists(lat_geo):
                    # Extract transform from VRT/XML
                    xml_file = lat_geo + '.xml'
                    if os.path.exists(xml_file):
                        return self._parse_isce_xml_transform(xml_file)

        logger.warning("No geocoding information found")
        return None

    def _parse_isce_xml_transform(self, xml_path: str) -> Dict[str, Any]:
        """Parse geotransform from ISCE XML file."""
        import xml.etree.ElementTree as ET

        tree = ET.parse(xml_path)
        root = tree.getroot()

        transform = {}

        for prop in root.findall('.//property'):
            name = prop.get('name', '').upper()
            value = prop.find('value')

            if value is not None:
                if name == 'FIRST_LATITUDE':
                    transform['north'] = float(value.text)
                elif name == 'FIRST_LONGITUDE':
                    transform['west'] = float(value.text)
                elif name == 'DELTA_LATITUDE':
                    transform['lat_step'] = float(value.text)
                elif name == 'DELTA_LONGITUDE':
                    transform['lon_step'] = float(value.text)
                elif name == 'WIDTH':
                    transform['width'] = int(value.text)
                elif name == 'LENGTH':
                    transform['height'] = int(value.text)

        return {'type': 'affine', **transform}

    def _convert_slc(
        self,
        slc_info: Dict[str, Any],
        output_dir: str,
        geo_transform: Optional[Dict[str, Any]],
        compress: str
    ) -> str:
        """Convert a single SLC file to GeoTIFF."""
        date_str = slc_info['date']
        input_path = slc_info['path']
        output_path = os.path.join(output_dir, f'{date_str}_slc.tif')

        # Read SLC metadata
        width, height, dtype = self._read_slc_metadata(slc_info)

        # Read SLC data
        slc_data = self._read_slc_data(input_path, width, height, dtype)

        # Apply geocoding if transform available
        if geo_transform and geo_transform['type'] == 'lut':
            # Use LUT-based geocoding
            slc_data, transform, projection = self._geocode_with_lut(
                slc_data, geo_transform
            )
        elif geo_transform and geo_transform['type'] == 'affine':
            # Direct affine transform
            transform = (
                geo_transform['west'],
                geo_transform['lon_step'],
                0,
                geo_transform['north'],
                0,
                geo_transform['lat_step'],
            )
            projection = self._get_wkt_projection()
        else:
            # No geocoding, use pixel coordinates
            transform = (0, 1, 0, 0, 0, -1)
            projection = ''

        # Write GeoTIFF
        self._write_complex_geotiff(
            slc_data, output_path, transform, projection, compress
        )

        return output_path

    def _read_slc_metadata(
        self,
        slc_info: Dict[str, Any]
    ) -> Tuple[int, int, np.dtype]:
        """Read SLC dimensions and data type from XML."""
        # Try VRT first
        if slc_info.get('vrt') and os.path.exists(slc_info['vrt']):
            ds = gdal.Open(slc_info['vrt'])
            if ds:
                width = ds.RasterXSize
                height = ds.RasterYSize
                ds = None
                return width, height, np.complex64

        # Try XML
        if slc_info.get('xml') and os.path.exists(slc_info['xml']):
            import xml.etree.ElementTree as ET

            tree = ET.parse(slc_info['xml'])
            root = tree.getroot()

            width = height = None

            for prop in root.findall('.//property'):
                name = prop.get('name', '').upper()
                value = prop.find('value')

                if value is not None:
                    if name == 'WIDTH':
                        width = int(value.text)
                    elif name == 'LENGTH':
                        height = int(value.text)

            if width and height:
                return width, height, np.complex64

        # Estimate from file size
        file_size = os.path.getsize(slc_info['path'])

        # Assume complex64 (8 bytes per pixel)
        # Estimate based on Sentinel-1 typical dimensions
        bytes_per_pixel = 8

        # Try common aspect ratios for Sentinel-1
        for w in [5000, 10000, 15000, 20000, 25000]:
            h = file_size // (w * bytes_per_pixel)
            if h > 1000 and h < 50000:
                logger.warning(f"Estimated dimensions: {w}x{h}")
                return w, h, np.complex64

        raise ValueError("Could not determine SLC dimensions")

    def _read_slc_data(
        self,
        path: str,
        width: int,
        height: int,
        dtype: np.dtype
    ) -> np.ndarray:
        """Read SLC binary data."""
        # Check for VRT
        vrt_path = path + '.vrt'
        if os.path.exists(vrt_path):
            ds = gdal.Open(vrt_path)
            if ds:
                # Read as complex
                real = ds.GetRasterBand(1).ReadAsArray()
                if ds.RasterCount > 1:
                    imag = ds.GetRasterBand(2).ReadAsArray()
                    data = real + 1j * imag
                else:
                    # Already complex
                    data = real
                ds = None
                return data.astype(np.complex64)

        # Read raw binary
        data = np.fromfile(path, dtype=dtype)

        # Reshape
        expected_size = width * height
        if data.size != expected_size:
            logger.warning(
                f"Size mismatch: expected {expected_size}, got {data.size}"
            )
            # Try to reshape anyway
            data = data[:expected_size]

        return data.reshape(height, width)

    def _geocode_with_lut(
        self,
        data: np.ndarray,
        geo_transform: Dict[str, Any]
    ) -> Tuple[np.ndarray, tuple, str]:
        """
        Geocode data using lat/lon lookup tables.

        This is a simplified geocoding - for production use,
        consider using ISCE2's geocodeGdal.py
        """
        from scipy import interpolate

        # Read lat/lon LUTs
        lat_data = np.fromfile(geo_transform['lat_file'], dtype=np.float64)
        lon_data = np.fromfile(geo_transform['lon_file'], dtype=np.float64)

        # Reshape to match data
        h, w = data.shape
        lat_data = lat_data.reshape(h, w)
        lon_data = lon_data.reshape(h, w)

        # Determine output bounds
        lat_min, lat_max = np.nanmin(lat_data), np.nanmax(lat_data)
        lon_min, lon_max = np.nanmin(lon_data), np.nanmax(lon_data)

        # Determine output spacing
        if self.pixel_spacing:
            spacing = self.pixel_spacing
        else:
            # Auto-determine from median spacing
            lat_spacing = np.median(np.abs(np.diff(lat_data, axis=0)))
            lon_spacing = np.median(np.abs(np.diff(lon_data, axis=1)))
            spacing = max(lat_spacing, lon_spacing)

        # Create output grid
        out_lats = np.arange(lat_max, lat_min - spacing, -spacing)
        out_lons = np.arange(lon_min, lon_max + spacing, spacing)

        out_height = len(out_lats)
        out_width = len(out_lons)

        # Interpolate (simplified - real geocoding is more complex)
        # For production, use ISCE2's geocoding tools

        # Create output array
        geocoded = np.full((out_height, out_width), np.nan, dtype=np.complex64)

        # Simple nearest-neighbor assignment
        for i in range(h):
            for j in range(w):
                lat = lat_data[i, j]
                lon = lon_data[i, j]

                if np.isnan(lat) or np.isnan(lon):
                    continue

                # Find output pixel
                out_i = int((lat_max - lat) / spacing)
                out_j = int((lon - lon_min) / spacing)

                if 0 <= out_i < out_height and 0 <= out_j < out_width:
                    geocoded[out_i, out_j] = data[i, j]

        # Create geotransform
        transform = (lon_min, spacing, 0, lat_max, 0, -spacing)
        projection = self._get_wkt_projection()

        return geocoded, transform, projection

    def _get_wkt_projection(self) -> str:
        """Get WKT projection string."""
        srs = osr.SpatialReference()
        srs.SetFromUserInput(self.output_crs)
        return srs.ExportToWkt()

    def _write_complex_geotiff(
        self,
        data: np.ndarray,
        output_path: str,
        transform: tuple,
        projection: str,
        compress: str
    ) -> None:
        """
        Write complex SLC data to GeoTIFF.

        Writes as two bands (real, imaginary) since standard
        GeoTIFF doesn't support complex types natively.
        """
        height, width = data.shape

        driver = gdal.GetDriverByName('GTiff')
        options = [
            'TILED=YES',
            f'COMPRESS={compress}',
            'BIGTIFF=IF_SAFER',
            'INTERLEAVE=BAND',
        ]

        # Create dataset with 2 bands (real, imag)
        ds = driver.Create(
            output_path, width, height, 2,
            gdal.GDT_Float32, options=options
        )

        ds.SetGeoTransform(transform)
        if projection:
            ds.SetProjection(projection)

        # Write real part
        band1 = ds.GetRasterBand(1)
        band1.WriteArray(data.real.astype(np.float32))
        band1.SetDescription('Real')

        # Write imaginary part
        band2 = ds.GetRasterBand(2)
        band2.WriteArray(data.imag.astype(np.float32))
        band2.SetDescription('Imaginary')

        ds.FlushCache()
        ds = None

        logger.debug(f"Wrote: {output_path}")


def batch_convert(
    isce2_dirs: List[str],
    output_base_dir: str,
    **kwargs
) -> Dict[str, List[str]]:
    """
    Convert multiple ISCE2 stacks.

    Args:
        isce2_dirs: List of ISCE2 working directories
        output_base_dir: Base output directory
        **kwargs: Arguments passed to SLCConverter.to_geotiff

    Returns:
        Dictionary mapping input dirs to output file lists
    """
    converter = SLCConverter()
    results = {}

    for isce2_dir in isce2_dirs:
        name = os.path.basename(isce2_dir.rstrip('/'))
        output_dir = os.path.join(output_base_dir, name)

        try:
            output_files = converter.to_geotiff(isce2_dir, output_dir, **kwargs)
            results[isce2_dir] = output_files
        except Exception as e:
            logger.error(f"Failed to convert {isce2_dir}: {e}")
            results[isce2_dir] = []

    return results
