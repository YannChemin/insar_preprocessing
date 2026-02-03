"""
Sentinel-1 data search module.

Provides unified interface for searching Sentinel-1 SLC products
from ASF and Copernicus data catalogs.
"""

import json
import logging
from datetime import datetime, date
from typing import List, Dict, Any, Optional, Union, Tuple
from dataclasses import dataclass, asdict
from pathlib import Path

logger = logging.getLogger(__name__)


@dataclass
class S1Product:
    """Sentinel-1 product metadata."""
    granule_name: str
    platform: str
    beam_mode: str
    polarization: str
    orbit_direction: str
    relative_orbit: int
    absolute_orbit: int
    acquisition_date: datetime
    processing_date: datetime
    start_time: datetime
    end_time: datetime
    frame_number: Optional[int]
    path_number: int
    geometry: Dict[str, Any]  # GeoJSON geometry
    download_url: str
    file_size: int  # bytes
    checksum: Optional[str]
    source: str  # 'asf' or 'copernicus'

    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary."""
        d = asdict(self)
        # Convert datetime to string
        for key in ['acquisition_date', 'processing_date', 'start_time', 'end_time']:
            if d[key] is not None:
                d[key] = d[key].isoformat()
        return d

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "S1Product":
        """Create from dictionary."""
        # Convert string to datetime
        for key in ['acquisition_date', 'processing_date', 'start_time', 'end_time']:
            if d[key] is not None and isinstance(d[key], str):
                d[key] = datetime.fromisoformat(d[key])
        return cls(**d)

    @property
    def date_str(self) -> str:
        """Get acquisition date as string (YYYYMMDD)."""
        return self.acquisition_date.strftime('%Y%m%d')

    @property
    def file_size_gb(self) -> float:
        """Get file size in GB."""
        return self.file_size / (1024**3)


class S1Searcher:
    """
    Unified Sentinel-1 product searcher.

    Supports searching ASF DAAC and Copernicus Data Space.

    Example:
        >>> searcher = S1Searcher()
        >>> results = searcher.search(
        ...     bbox=(-3.0, 38.0, -2.0, 39.0),
        ...     start_date='2020-01-01',
        ...     end_date='2020-12-31'
        ... )
    """

    def __init__(self, source: str = 'asf'):
        """
        Initialize searcher.

        Args:
            source: Data source ('asf' or 'copernicus')
        """
        self.source = source.lower()

        if self.source == 'asf':
            self._init_asf()
        elif self.source == 'copernicus':
            self._init_copernicus()
        else:
            raise ValueError(f"Unknown source: {source}")

    def _init_asf(self):
        """Initialize ASF search."""
        try:
            import asf_search as asf
            self._asf = asf
            logger.info("Initialized ASF search")
        except ImportError:
            raise ImportError(
                "asf_search is required for ASF data. "
                "Install with: pip install asf_search"
            )

    def _init_copernicus(self):
        """Initialize Copernicus search."""
        self._cdse_api_url = "https://catalogue.dataspace.copernicus.eu/odata/v1"
        logger.info("Initialized Copernicus Data Space search")

    def search(
        self,
        bbox: Tuple[float, float, float, float],
        start_date: Union[str, date, datetime],
        end_date: Union[str, date, datetime],
        platform: str = 'S1',
        beam_mode: str = 'IW',
        polarization: str = 'VV',
        orbit_direction: Optional[str] = None,
        relative_orbit: Optional[int] = None,
        max_results: int = 500,
    ) -> List[S1Product]:
        """
        Search for Sentinel-1 SLC products.

        Args:
            bbox: Bounding box (west, south, east, north) in WGS84
            start_date: Start date (YYYY-MM-DD or datetime)
            end_date: End date (YYYY-MM-DD or datetime)
            platform: Platform ('S1', 'S1A', 'S1B')
            beam_mode: Beam mode ('IW', 'EW', 'SM')
            polarization: Polarization ('VV', 'VH', 'VV+VH')
            orbit_direction: 'ascending' or 'descending' (None for both)
            relative_orbit: Specific relative orbit number
            max_results: Maximum number of results

        Returns:
            List of S1Product objects
        """
        # Parse dates
        if isinstance(start_date, str):
            start_date = datetime.strptime(start_date, '%Y-%m-%d')
        if isinstance(end_date, str):
            end_date = datetime.strptime(end_date, '%Y-%m-%d')

        logger.info(f"Searching for S1 SLC data: {start_date.date()} to {end_date.date()}")
        logger.info(f"  Bbox: {bbox}")
        logger.info(f"  Platform: {platform}, Mode: {beam_mode}, Pol: {polarization}")

        if self.source == 'asf':
            return self._search_asf(
                bbox, start_date, end_date, platform, beam_mode,
                polarization, orbit_direction, relative_orbit, max_results
            )
        else:
            return self._search_copernicus(
                bbox, start_date, end_date, platform, beam_mode,
                polarization, orbit_direction, relative_orbit, max_results
            )

    def _search_asf(
        self,
        bbox: Tuple[float, float, float, float],
        start_date: datetime,
        end_date: datetime,
        platform: str,
        beam_mode: str,
        polarization: str,
        orbit_direction: Optional[str],
        relative_orbit: Optional[int],
        max_results: int,
    ) -> List[S1Product]:
        """Search ASF DAAC."""
        # Build search parameters
        opts = {
            'intersectsWith': f'POLYGON(({bbox[0]} {bbox[1]}, {bbox[2]} {bbox[1]}, '
                             f'{bbox[2]} {bbox[3]}, {bbox[0]} {bbox[3]}, {bbox[0]} {bbox[1]}))',
            'start': start_date,
            'end': end_date,
            'beamMode': self._asf.BEAMMODE[beam_mode],
            'processingLevel': self._asf.PRODUCT_TYPE.SLC,
            'maxResults': max_results,
        }

        # Platform
        if platform.upper() == 'S1A':
            opts['platform'] = self._asf.PLATFORM.SENTINEL1A
        elif platform.upper() == 'S1B':
            opts['platform'] = self._asf.PLATFORM.SENTINEL1B
        else:
            opts['platform'] = [self._asf.PLATFORM.SENTINEL1A, self._asf.PLATFORM.SENTINEL1B]

        # Polarization
        pol_map = {
            'VV': self._asf.POLARIZATION.VV,
            'VH': self._asf.POLARIZATION.VH,
            'VV+VH': self._asf.POLARIZATION.VV_VH,
            'HH': self._asf.POLARIZATION.HH,
            'HV': self._asf.POLARIZATION.HV,
        }
        if polarization.upper() in pol_map:
            opts['polarization'] = pol_map[polarization.upper()]

        # Flight direction
        if orbit_direction:
            if orbit_direction.lower() == 'ascending':
                opts['flightDirection'] = self._asf.FLIGHT_DIRECTION.ASCENDING
            else:
                opts['flightDirection'] = self._asf.FLIGHT_DIRECTION.DESCENDING

        # Relative orbit
        if relative_orbit:
            opts['relativeOrbit'] = relative_orbit

        # Execute search
        results = self._asf.search(**opts)
        logger.info(f"Found {len(results)} products from ASF")

        # Convert to S1Product objects
        products = []
        for r in results:
            try:
                props = r.properties
                geom = r.geometry

                product = S1Product(
                    granule_name=props['sceneName'],
                    platform=props['platform'],
                    beam_mode=props['beamModeType'],
                    polarization=props['polarization'],
                    orbit_direction=props['flightDirection'],
                    relative_orbit=int(props['pathNumber']),
                    absolute_orbit=int(props['orbit']),
                    acquisition_date=datetime.strptime(
                        props['startTime'][:19], '%Y-%m-%dT%H:%M:%S'
                    ),
                    processing_date=datetime.strptime(
                        props['processingDate'][:19], '%Y-%m-%dT%H:%M:%S'
                    ),
                    start_time=datetime.strptime(
                        props['startTime'][:19], '%Y-%m-%dT%H:%M:%S'
                    ),
                    end_time=datetime.strptime(
                        props['stopTime'][:19], '%Y-%m-%dT%H:%M:%S'
                    ),
                    frame_number=props.get('frameNumber'),
                    path_number=int(props['pathNumber']),
                    geometry=geom,
                    download_url=props['url'],
                    file_size=int(props.get('bytes', 0)),
                    checksum=props.get('md5sum'),
                    source='asf',
                )
                products.append(product)
            except Exception as e:
                logger.warning(f"Error parsing product: {e}")
                continue

        return products

    def _search_copernicus(
        self,
        bbox: Tuple[float, float, float, float],
        start_date: datetime,
        end_date: datetime,
        platform: str,
        beam_mode: str,
        polarization: str,
        orbit_direction: Optional[str],
        relative_orbit: Optional[int],
        max_results: int,
    ) -> List[S1Product]:
        """Search Copernicus Data Space Ecosystem."""
        import requests

        # Build OData filter
        filters = [
            f"Collection/Name eq 'SENTINEL-1'",
            f"Attributes/OData.CSC.StringAttribute/any(att:att/Name eq 'productType' and att/OData.CSC.StringAttribute/Value eq 'SLC')",
            f"ContentDate/Start ge {start_date.isoformat()}Z",
            f"ContentDate/Start le {end_date.isoformat()}Z",
            f"OData.CSC.Intersects(area=geography'SRID=4326;POLYGON(({bbox[0]} {bbox[1]},{bbox[2]} {bbox[1]},{bbox[2]} {bbox[3]},{bbox[0]} {bbox[3]},{bbox[0]} {bbox[1]}))')",
        ]

        # Platform
        if platform.upper() in ['S1A', 'S1B']:
            filters.append(
                f"Attributes/OData.CSC.StringAttribute/any(att:att/Name eq 'platformShortName' and att/OData.CSC.StringAttribute/Value eq 'SENTINEL-1{platform[-1]}')"
            )

        # Beam mode
        if beam_mode:
            filters.append(
                f"Attributes/OData.CSC.StringAttribute/any(att:att/Name eq 'operationalMode' and att/OData.CSC.StringAttribute/Value eq '{beam_mode}')"
            )

        # Build query
        filter_str = " and ".join(filters)
        url = f"{self._cdse_api_url}/Products?$filter={filter_str}&$top={max_results}&$orderby=ContentDate/Start desc"

        response = requests.get(url, timeout=60)
        response.raise_for_status()

        data = response.json()
        results = data.get('value', [])

        logger.info(f"Found {len(results)} products from Copernicus")

        # Convert to S1Product objects
        products = []
        for r in results:
            try:
                # Parse attributes
                attrs = {a['Name']: a.get('Value') for a in r.get('Attributes', [])}

                product = S1Product(
                    granule_name=r['Name'],
                    platform=attrs.get('platformShortName', 'SENTINEL-1'),
                    beam_mode=attrs.get('operationalMode', beam_mode),
                    polarization=attrs.get('polarisation', polarization),
                    orbit_direction=attrs.get('orbitDirection', ''),
                    relative_orbit=int(attrs.get('relativeOrbitNumber', 0)),
                    absolute_orbit=int(attrs.get('orbitNumber', 0)),
                    acquisition_date=datetime.fromisoformat(
                        r['ContentDate']['Start'].replace('Z', '')
                    ),
                    processing_date=datetime.fromisoformat(
                        r['PublicationDate'].replace('Z', '')
                    ),
                    start_time=datetime.fromisoformat(
                        r['ContentDate']['Start'].replace('Z', '')
                    ),
                    end_time=datetime.fromisoformat(
                        r['ContentDate']['End'].replace('Z', '')
                    ),
                    frame_number=None,
                    path_number=int(attrs.get('relativeOrbitNumber', 0)),
                    geometry=r.get('Footprint', {}),
                    download_url=f"https://zipper.dataspace.copernicus.eu/odata/v1/Products({r['Id']})/$value",
                    file_size=int(r.get('ContentLength', 0)),
                    checksum=None,
                    source='copernicus',
                )
                products.append(product)
            except Exception as e:
                logger.warning(f"Error parsing product: {e}")
                continue

        return products

    def filter_by_orbit(
        self,
        products: List[S1Product],
        relative_orbit: int
    ) -> List[S1Product]:
        """Filter products by relative orbit number."""
        return [p for p in products if p.relative_orbit == relative_orbit]

    def filter_by_direction(
        self,
        products: List[S1Product],
        direction: str
    ) -> List[S1Product]:
        """Filter products by orbit direction."""
        direction = direction.lower()
        return [
            p for p in products
            if p.orbit_direction.lower() == direction
        ]

    def group_by_orbit(
        self,
        products: List[S1Product]
    ) -> Dict[int, List[S1Product]]:
        """Group products by relative orbit number."""
        groups = {}
        for p in products:
            if p.relative_orbit not in groups:
                groups[p.relative_orbit] = []
            groups[p.relative_orbit].append(p)

        # Sort each group by date
        for orbit in groups:
            groups[orbit].sort(key=lambda x: x.acquisition_date)

        return groups


def save_search_results(products: List[S1Product], output_path: str) -> None:
    """Save search results to JSON file."""
    data = {
        'count': len(products),
        'search_date': datetime.now().isoformat(),
        'products': [p.to_dict() for p in products]
    }

    with open(output_path, 'w') as f:
        json.dump(data, f, indent=2)

    logger.info(f"Saved {len(products)} products to {output_path}")


def load_search_results(input_path: str) -> List[S1Product]:
    """Load search results from JSON file."""
    with open(input_path) as f:
        data = json.load(f)

    products = [S1Product.from_dict(p) for p in data['products']]
    logger.info(f"Loaded {len(products)} products from {input_path}")

    return products
