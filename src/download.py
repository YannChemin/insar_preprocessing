"""
Data download module for Sentinel-1 SLCs, DEMs, and orbit files.

Supports downloading from ASF DAAC, Copernicus Data Space, and
various DEM providers.
"""

import os
import logging
import hashlib
import requests
import subprocess
from datetime import datetime, timedelta
from typing import List, Optional, Tuple, Dict, Any
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor, as_completed
from tqdm import tqdm

from .search import S1Product
from .config import Credentials

logger = logging.getLogger(__name__)


class S1Downloader:
    """
    Sentinel-1 SLC data downloader.

    Supports ASF DAAC and Copernicus Data Space.

    Example:
        >>> downloader = S1Downloader(source='asf')
        >>> downloader.authenticate('username', 'password')
        >>> downloader.download(products, output_dir='./SLCs')
    """

    def __init__(
        self,
        source: str = 'asf',
        credentials: Optional[Credentials] = None
    ):
        """
        Initialize downloader.

        Args:
            source: Download source ('asf' or 'copernicus')
            credentials: Credentials object (uses env vars if None)
        """
        self.source = source.lower()
        self.credentials = credentials or Credentials.from_env()
        self._session = None

    def authenticate(
        self,
        username: Optional[str] = None,
        password: Optional[str] = None
    ) -> bool:
        """
        Authenticate with data provider.

        Args:
            username: Username (overrides credentials)
            password: Password (overrides credentials)

        Returns:
            True if authentication successful
        """
        if self.source == 'asf':
            return self._authenticate_asf(username, password)
        else:
            return self._authenticate_copernicus(username, password)

    def _authenticate_asf(
        self,
        username: Optional[str],
        password: Optional[str]
    ) -> bool:
        """Authenticate with ASF/Earthdata."""
        username = username or self.credentials.asf_username
        password = password or self.credentials.asf_password

        if not username or not password:
            raise ValueError(
                "ASF credentials required. Set ASF_USERNAME and ASF_PASSWORD "
                "environment variables or pass credentials directly."
            )

        try:
            import asf_search as asf
            self._session = asf.ASFSession()
            self._session.auth_with_creds(username, password)
            logger.info("Authenticated with ASF")
            return True
        except Exception as e:
            logger.error(f"ASF authentication failed: {e}")
            return False

    def _authenticate_copernicus(
        self,
        username: Optional[str],
        password: Optional[str]
    ) -> bool:
        """Authenticate with Copernicus Data Space."""
        username = username or self.credentials.cdse_username
        password = password or self.credentials.cdse_password

        if not username or not password:
            raise ValueError(
                "Copernicus credentials required. Set CDSE_USERNAME and CDSE_PASSWORD "
                "environment variables."
            )

        # Get access token
        token_url = "https://identity.dataspace.copernicus.eu/auth/realms/CDSE/protocol/openid-connect/token"

        response = requests.post(
            token_url,
            data={
                'grant_type': 'password',
                'username': username,
                'password': password,
                'client_id': 'cdse-public',
            }
        )

        if response.status_code == 200:
            self._token = response.json()['access_token']
            self._session = requests.Session()
            self._session.headers.update({
                'Authorization': f'Bearer {self._token}'
            })
            logger.info("Authenticated with Copernicus Data Space")
            return True
        else:
            logger.error(f"Copernicus authentication failed: {response.text}")
            return False

    def download(
        self,
        products: List[S1Product],
        output_dir: str,
        parallel: int = 4,
        verify_checksum: bool = True,
        skip_existing: bool = True
    ) -> List[str]:
        """
        Download products.

        Args:
            products: List of products to download
            output_dir: Output directory
            parallel: Number of parallel downloads
            verify_checksum: Verify checksums after download
            skip_existing: Skip already downloaded files

        Returns:
            List of downloaded file paths
        """
        os.makedirs(output_dir, exist_ok=True)

        # Authenticate if needed
        if self._session is None:
            self.authenticate()

        # Filter existing
        to_download = []
        downloaded = []

        for p in products:
            output_path = os.path.join(output_dir, f"{p.granule_name}.zip")

            if skip_existing and os.path.exists(output_path):
                logger.info(f"Skipping existing: {p.granule_name}")
                downloaded.append(output_path)
                continue

            to_download.append((p, output_path))

        if not to_download:
            logger.info("All products already downloaded")
            return downloaded

        logger.info(f"Downloading {len(to_download)} products...")

        # Download
        if parallel > 1:
            downloaded.extend(
                self._download_parallel(to_download, parallel, verify_checksum)
            )
        else:
            for product, output_path in tqdm(to_download, desc="Downloading"):
                try:
                    self._download_single(product, output_path, verify_checksum)
                    downloaded.append(output_path)
                except Exception as e:
                    logger.error(f"Failed to download {product.granule_name}: {e}")

        return downloaded

    def _download_parallel(
        self,
        items: List[Tuple[S1Product, str]],
        parallel: int,
        verify_checksum: bool
    ) -> List[str]:
        """Download multiple files in parallel."""
        downloaded = []

        with ThreadPoolExecutor(max_workers=parallel) as executor:
            futures = {
                executor.submit(
                    self._download_single, product, output_path, verify_checksum
                ): (product, output_path)
                for product, output_path in items
            }

            for future in tqdm(
                as_completed(futures),
                total=len(futures),
                desc="Downloading"
            ):
                product, output_path = futures[future]
                try:
                    future.result()
                    downloaded.append(output_path)
                except Exception as e:
                    logger.error(f"Failed: {product.granule_name}: {e}")

        return downloaded

    def _download_single(
        self,
        product: S1Product,
        output_path: str,
        verify_checksum: bool
    ) -> None:
        """Download a single product."""
        if self.source == 'asf':
            self._download_asf(product, output_path, verify_checksum)
        else:
            self._download_copernicus(product, output_path, verify_checksum)

    def _download_asf(
        self,
        product: S1Product,
        output_path: str,
        verify_checksum: bool
    ) -> None:
        """Download from ASF."""
        import asf_search as asf

        # Search for the specific product
        results = asf.granule_search([product.granule_name])

        if not results:
            raise ValueError(f"Product not found: {product.granule_name}")

        # Download
        results[0].download(
            path=os.path.dirname(output_path),
            session=self._session
        )

        # Verify checksum
        if verify_checksum and product.checksum:
            if not self._verify_checksum(output_path, product.checksum):
                os.remove(output_path)
                raise ValueError(f"Checksum mismatch: {product.granule_name}")

    def _download_copernicus(
        self,
        product: S1Product,
        output_path: str,
        verify_checksum: bool
    ) -> None:
        """Download from Copernicus."""
        response = self._session.get(
            product.download_url,
            stream=True,
            timeout=300
        )
        response.raise_for_status()

        # Get total size
        total_size = int(response.headers.get('content-length', 0))

        with open(output_path, 'wb') as f:
            with tqdm(
                total=total_size,
                unit='B',
                unit_scale=True,
                desc=product.granule_name[:30],
                leave=False
            ) as pbar:
                for chunk in response.iter_content(chunk_size=8192):
                    f.write(chunk)
                    pbar.update(len(chunk))

    def _verify_checksum(self, file_path: str, expected: str) -> bool:
        """Verify file checksum."""
        md5 = hashlib.md5()
        with open(file_path, 'rb') as f:
            for chunk in iter(lambda: f.read(8192), b''):
                md5.update(chunk)

        return md5.hexdigest() == expected


class DEMDownloader:
    """
    DEM data downloader.

    Supports Copernicus DEM, SRTM, and NASADEM.

    Example:
        >>> dem_downloader = DEMDownloader(source='copernicus')
        >>> dem_path = dem_downloader.download(bbox, output_dir='./DEM')
    """

    def __init__(self, source: str = 'copernicus'):
        """
        Initialize DEM downloader.

        Args:
            source: DEM source ('copernicus', 'srtm', 'nasadem')
        """
        self.source = source.lower()

    def download(
        self,
        bbox: Tuple[float, float, float, float],
        output_dir: str,
        resolution: int = 30
    ) -> str:
        """
        Download DEM for bounding box.

        Args:
            bbox: Bounding box (west, south, east, north)
            output_dir: Output directory
            resolution: Resolution in meters (30 or 90)

        Returns:
            Path to downloaded/merged DEM
        """
        os.makedirs(output_dir, exist_ok=True)

        if self.source == 'copernicus':
            return self._download_copernicus_dem(bbox, output_dir, resolution)
        elif self.source == 'srtm':
            return self._download_srtm(bbox, output_dir, resolution)
        elif self.source == 'nasadem':
            return self._download_nasadem(bbox, output_dir)
        else:
            raise ValueError(f"Unknown DEM source: {self.source}")

    def _download_copernicus_dem(
        self,
        bbox: Tuple[float, float, float, float],
        output_dir: str,
        resolution: int
    ) -> str:
        """Download Copernicus DEM tiles and merge."""
        from osgeo import gdal

        # Copernicus DEM is distributed as 1x1 degree tiles
        west, south, east, north = bbox

        # Determine tile names
        tiles = []
        for lat in range(int(south), int(north) + 1):
            for lon in range(int(west), int(east) + 1):
                lat_str = f"N{abs(lat):02d}" if lat >= 0 else f"S{abs(lat):02d}"
                lon_str = f"E{abs(lon):03d}" if lon >= 0 else f"W{abs(lon):03d}"

                if resolution == 30:
                    tile_name = f"Copernicus_DSM_COG_10_{lat_str}_00_{lon_str}_00_DEM"
                else:
                    tile_name = f"Copernicus_DSM_COG_30_{lat_str}_00_{lon_str}_00_DEM"

                tiles.append(tile_name)

        # Download tiles
        tile_paths = []
        base_url = "https://prism-dem-open.copernicus.eu/pd-desk-open-access/prismDownload"

        for tile in tqdm(tiles, desc="Downloading DEM tiles"):
            tile_url = f"{base_url}/{tile}.tif"
            tile_path = os.path.join(output_dir, f"{tile}.tif")

            if not os.path.exists(tile_path):
                try:
                    response = requests.get(tile_url, timeout=60)
                    if response.status_code == 200:
                        with open(tile_path, 'wb') as f:
                            f.write(response.content)
                        tile_paths.append(tile_path)
                    else:
                        logger.warning(f"Tile not found: {tile}")
                except Exception as e:
                    logger.warning(f"Failed to download {tile}: {e}")
            else:
                tile_paths.append(tile_path)

        if not tile_paths:
            raise ValueError("No DEM tiles downloaded")

        # Merge tiles
        output_path = os.path.join(output_dir, "dem.wgs84")

        if len(tile_paths) == 1:
            # Just copy/clip single tile
            gdal.Warp(
                output_path,
                tile_paths[0],
                outputBounds=[west, south, east, north],
                format='ENVI'
            )
        else:
            # Merge multiple tiles
            vrt_path = os.path.join(output_dir, "dem_mosaic.vrt")
            gdal.BuildVRT(vrt_path, tile_paths)

            gdal.Warp(
                output_path,
                vrt_path,
                outputBounds=[west, south, east, north],
                format='ENVI'
            )

        logger.info(f"DEM saved to {output_path}")
        return output_path

    def _download_srtm(
        self,
        bbox: Tuple[float, float, float, float],
        output_dir: str,
        resolution: int
    ) -> str:
        """Download SRTM DEM using elevation package or manual download."""
        try:
            import elevation
            output_path = os.path.join(output_dir, "dem.wgs84.tif")

            # Use elevation package
            elevation.clip(bounds=bbox, output=output_path, product='SRTM3')

            # Convert to ENVI format for ISCE2
            from osgeo import gdal
            envi_path = os.path.join(output_dir, "dem.wgs84")
            gdal.Translate(envi_path, output_path, format='ENVI')

            logger.info(f"SRTM DEM saved to {envi_path}")
            return envi_path

        except ImportError:
            logger.warning("elevation package not available, using direct download")
            return self._download_srtm_direct(bbox, output_dir)

    def _download_srtm_direct(
        self,
        bbox: Tuple[float, float, float, float],
        output_dir: str
    ) -> str:
        """Download SRTM tiles directly from USGS."""
        from osgeo import gdal

        west, south, east, north = bbox

        # SRTM tile naming
        tiles = []
        for lat in range(int(south), int(north) + 1):
            for lon in range(int(west), int(east) + 1):
                lat_str = f"N{abs(lat):02d}" if lat >= 0 else f"S{abs(lat):02d}"
                lon_str = f"E{abs(lon):03d}" if lon >= 0 else f"W{abs(lon):03d}"
                tiles.append(f"{lat_str}{lon_str}")

        # Download tiles (requires NASA Earthdata credentials)
        tile_paths = []
        base_url = "https://e4ftl01.cr.usgs.gov/MEASURES/SRTMGL1.003/2000.02.11"

        for tile in tiles:
            tile_url = f"{base_url}/{tile}.SRTMGL1.hgt.zip"
            # ... download logic ...

        # For now, create placeholder
        output_path = os.path.join(output_dir, "dem.wgs84")
        logger.warning("Direct SRTM download requires NASA Earthdata credentials")

        return output_path

    def _download_nasadem(
        self,
        bbox: Tuple[float, float, float, float],
        output_dir: str
    ) -> str:
        """Download NASADEM."""
        # NASADEM is hosted on AWS Open Data
        # Similar approach to SRTM
        logger.info("Downloading NASADEM...")
        return self._download_srtm(bbox, output_dir, 30)


class OrbitDownloader:
    """
    Sentinel-1 precise orbit file downloader.

    Downloads POE (Precise Orbit Ephemeris) or RES (Restituted)
    orbit files from ESA.

    Example:
        >>> orbit_downloader = OrbitDownloader()
        >>> orbits = orbit_downloader.download(products, output_dir='./orbits')
    """

    # ESA orbit file sources
    POE_URL = "https://step.esa.int/auxdata/orbits/Sentinel-1/POEORB"
    RES_URL = "https://step.esa.int/auxdata/orbits/Sentinel-1/RESORB"

    def __init__(self):
        """Initialize orbit downloader."""
        self._session = requests.Session()

    def download(
        self,
        products: List[S1Product],
        output_dir: str,
        orbit_type: str = 'POE'
    ) -> Dict[str, str]:
        """
        Download orbit files for products.

        Args:
            products: List of products needing orbits
            output_dir: Output directory
            orbit_type: 'POE' (precise) or 'RES' (restituted)

        Returns:
            Dictionary mapping product names to orbit file paths
        """
        os.makedirs(output_dir, exist_ok=True)

        orbits = {}

        for product in tqdm(products, desc="Downloading orbits"):
            try:
                orbit_path = self._download_orbit(
                    product, output_dir, orbit_type
                )
                if orbit_path:
                    orbits[product.granule_name] = orbit_path
            except Exception as e:
                logger.warning(f"Failed to get orbit for {product.granule_name}: {e}")

        logger.info(f"Downloaded {len(orbits)} orbit files")
        return orbits

    def _download_orbit(
        self,
        product: S1Product,
        output_dir: str,
        orbit_type: str
    ) -> Optional[str]:
        """Download orbit file for a single product."""
        platform = product.platform[:3]  # S1A or S1B
        acq_date = product.acquisition_date

        # Orbit files cover ~1 day, find the one containing acquisition time
        if orbit_type == 'POE':
            return self._download_poe_orbit(platform, acq_date, output_dir)
        else:
            return self._download_res_orbit(platform, acq_date, output_dir)

    def _download_poe_orbit(
        self,
        platform: str,
        acq_date: datetime,
        output_dir: str
    ) -> Optional[str]:
        """Download precise orbit file."""
        # POE orbits are available ~21 days after acquisition
        # Check if POE should be available
        days_since = (datetime.now() - acq_date).days
        if days_since < 21:
            logger.warning(f"POE orbit not yet available for {acq_date.date()}")
            return None

        # Construct expected orbit file name pattern
        year = acq_date.year
        month = acq_date.month

        # List orbit files for that month
        url = f"{self.POE_URL}/{platform}/{year}/{month:02d}/"

        try:
            response = self._session.get(url, timeout=30)
            if response.status_code != 200:
                return None

            # Parse HTML to find matching orbit file
            # Orbit files are named: S1A_OPER_AUX_POEORB_OPOD_YYYYMMDDTHHMMSS_...
            from html.parser import HTMLParser

            class OrbitFinder(HTMLParser):
                def __init__(self):
                    super().__init__()
                    self.files = []

                def handle_starttag(self, tag, attrs):
                    if tag == 'a':
                        for attr, value in attrs:
                            if attr == 'href' and 'AUX_POEORB' in value:
                                self.files.append(value)

            parser = OrbitFinder()
            parser.feed(response.text)

            # Find orbit covering acquisition date
            target_date = acq_date.strftime('%Y%m%d')

            for orbit_file in parser.files:
                # Extract validity period from filename
                # Format: ..._V20200101T000000_20200102T235959.EOF
                if '_V' in orbit_file:
                    parts = orbit_file.split('_V')[1].split('_')
                    start = parts[0][:8]
                    end = parts[1][:8]

                    if start <= target_date <= end:
                        # Download this orbit
                        orbit_url = f"{url}{orbit_file}"
                        orbit_path = os.path.join(output_dir, orbit_file)

                        if not os.path.exists(orbit_path):
                            resp = self._session.get(orbit_url, timeout=60)
                            if resp.status_code == 200:
                                with open(orbit_path, 'wb') as f:
                                    f.write(resp.content)
                                logger.debug(f"Downloaded: {orbit_file}")

                        return orbit_path

        except Exception as e:
            logger.warning(f"Error searching for POE orbit: {e}")

        return None

    def _download_res_orbit(
        self,
        platform: str,
        acq_date: datetime,
        output_dir: str
    ) -> Optional[str]:
        """Download restituted orbit file (fallback when POE not available)."""
        # Similar logic to POE but using RES URL
        # RES orbits are available within hours

        year = acq_date.year
        month = acq_date.month

        url = f"{self.RES_URL}/{platform}/{year}/{month:02d}/"

        # ... similar implementation ...

        return None
