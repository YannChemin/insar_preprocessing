"""
Configuration management for InSAR preprocessing.

Handles credentials, paths, and processing parameters.
"""

import os
import yaml
import logging
from dataclasses import dataclass, field
from typing import Optional, Dict, Any
from pathlib import Path

logger = logging.getLogger(__name__)


@dataclass
class Credentials:
    """Data source credentials."""
    asf_username: Optional[str] = None
    asf_password: Optional[str] = None
    cdse_username: Optional[str] = None  # Copernicus Data Space
    cdse_password: Optional[str] = None
    earthdata_username: Optional[str] = None
    earthdata_password: Optional[str] = None

    @classmethod
    def from_env(cls) -> "Credentials":
        """Load credentials from environment variables."""
        return cls(
            asf_username=os.getenv("ASF_USERNAME"),
            asf_password=os.getenv("ASF_PASSWORD"),
            cdse_username=os.getenv("CDSE_USERNAME"),
            cdse_password=os.getenv("CDSE_PASSWORD"),
            earthdata_username=os.getenv("EARTHDATA_USERNAME"),
            earthdata_password=os.getenv("EARTHDATA_PASSWORD"),
        )

    def validate_asf(self) -> bool:
        """Check if ASF credentials are set."""
        return bool(self.asf_username and self.asf_password)

    def validate_cdse(self) -> bool:
        """Check if Copernicus credentials are set."""
        return bool(self.cdse_username and self.cdse_password)


@dataclass
class Config:
    """
    Main configuration for preprocessing pipeline.

    Attributes:
        credentials: Data source credentials
        work_dir: Working directory for all outputs
        dem_source: DEM source ('copernicus', 'srtm', 'nasadem')
        download_source: SLC download source ('asf', 'copernicus')
        n_parallel: Number of parallel downloads
        isce2_path: Path to ISCE2 installation
    """

    credentials: Credentials = field(default_factory=Credentials.from_env)
    work_dir: str = "./insar_work"
    dem_source: str = "copernicus"
    download_source: str = "asf"
    n_parallel: int = 4
    isce2_path: Optional[str] = None

    # Search defaults
    platform: str = "S1A"
    beam_mode: str = "IW"
    polarization: str = "VV"
    orbit_direction: Optional[str] = None  # 'ascending' or 'descending'

    # ISCE2 processing
    num_connections: int = 3
    azimuth_looks: int = 3
    range_looks: int = 9
    filter_strength: float = 0.5

    # Output
    output_crs: str = "EPSG:4326"
    output_format: str = "GTiff"

    def __post_init__(self):
        """Initialize after creation."""
        # Create work directory structure
        self.slc_dir = os.path.join(self.work_dir, "SLCs")
        self.dem_dir = os.path.join(self.work_dir, "DEM")
        self.orbit_dir = os.path.join(self.work_dir, "orbits")
        self.isce2_dir = os.path.join(self.work_dir, "isce2_work")
        self.output_dir = os.path.join(self.work_dir, "geotiff_stack")

        # Find ISCE2 if not specified
        if self.isce2_path is None:
            self.isce2_path = self._find_isce2()

    def _find_isce2(self) -> Optional[str]:
        """Try to find ISCE2 installation."""
        try:
            import isce
            return os.path.dirname(isce.__file__)
        except ImportError:
            # Check common locations
            common_paths = [
                "/opt/isce2",
                os.path.expanduser("~/isce2"),
                os.path.expanduser("~/tools/isce2"),
            ]
            for path in common_paths:
                if os.path.exists(path):
                    return path
            return None

    @classmethod
    def from_yaml(cls, yaml_path: str) -> "Config":
        """Load configuration from YAML file."""
        with open(yaml_path, 'r') as f:
            config_dict = yaml.safe_load(f)

        return cls.from_dict(config_dict)

    @classmethod
    def from_dict(cls, config_dict: Dict[str, Any]) -> "Config":
        """Create configuration from dictionary."""
        # Handle credentials
        creds_dict = config_dict.get('credentials', {})
        credentials = Credentials(
            asf_username=creds_dict.get('asf', {}).get('username') or os.getenv('ASF_USERNAME'),
            asf_password=creds_dict.get('asf', {}).get('password') or os.getenv('ASF_PASSWORD'),
            cdse_username=creds_dict.get('copernicus', {}).get('username') or os.getenv('CDSE_USERNAME'),
            cdse_password=creds_dict.get('copernicus', {}).get('password') or os.getenv('CDSE_PASSWORD'),
        )

        # Handle defaults
        defaults = config_dict.get('defaults', {})

        return cls(
            credentials=credentials,
            work_dir=config_dict.get('work_dir', './insar_work'),
            dem_source=defaults.get('dem_source', 'copernicus'),
            download_source=defaults.get('download_source', 'asf'),
            n_parallel=defaults.get('n_parallel', 4),
            isce2_path=config_dict.get('isce2_path'),
            platform=defaults.get('platform', 'S1A'),
            beam_mode=defaults.get('beam_mode', 'IW'),
            polarization=defaults.get('polarization', 'VV'),
        )

    def to_dict(self) -> Dict[str, Any]:
        """Convert configuration to dictionary."""
        return {
            'work_dir': self.work_dir,
            'defaults': {
                'dem_source': self.dem_source,
                'download_source': self.download_source,
                'n_parallel': self.n_parallel,
                'platform': self.platform,
                'beam_mode': self.beam_mode,
                'polarization': self.polarization,
            },
            'isce2': {
                'path': self.isce2_path,
                'azimuth_looks': self.azimuth_looks,
                'range_looks': self.range_looks,
            },
            'output': {
                'crs': self.output_crs,
                'format': self.output_format,
            },
        }

    def to_yaml(self, yaml_path: str) -> None:
        """Save configuration to YAML file."""
        with open(yaml_path, 'w') as f:
            yaml.dump(self.to_dict(), f, default_flow_style=False)

        logger.info(f"Saved configuration to {yaml_path}")

    def create_directories(self) -> None:
        """Create all working directories."""
        dirs = [
            self.work_dir,
            self.slc_dir,
            self.dem_dir,
            self.orbit_dir,
            self.isce2_dir,
            self.output_dir,
        ]

        for d in dirs:
            os.makedirs(d, exist_ok=True)
            logger.debug(f"Created directory: {d}")

    def validate(self) -> bool:
        """Validate configuration."""
        issues = []

        # Check credentials based on download source
        if self.download_source == 'asf':
            if not self.credentials.validate_asf():
                issues.append("ASF credentials not set (ASF_USERNAME, ASF_PASSWORD)")
        elif self.download_source == 'copernicus':
            if not self.credentials.validate_cdse():
                issues.append("Copernicus credentials not set (CDSE_USERNAME, CDSE_PASSWORD)")

        # Check ISCE2
        if self.isce2_path is None:
            issues.append("ISCE2 not found. Install with: conda install -c conda-forge isce2")

        if issues:
            for issue in issues:
                logger.warning(issue)
            return False

        return True

    def __str__(self) -> str:
        """String representation."""
        lines = [
            "InSAR Preprocessing Configuration:",
            f"  Work directory: {self.work_dir}",
            f"  Download source: {self.download_source}",
            f"  DEM source: {self.dem_source}",
            f"  Parallel downloads: {self.n_parallel}",
            f"  ISCE2 path: {self.isce2_path or 'Not found'}",
            f"  Platform: {self.platform}",
            f"  Beam mode: {self.beam_mode}",
        ]
        return "\n".join(lines)


def create_example_config(output_path: str) -> None:
    """Create example configuration file."""
    example = """# InSAR Preprocessing Configuration
# ==================================

# Working directory for all data and outputs
work_dir: ./insar_work

# Credentials (can also use environment variables)
credentials:
  asf:
    username: ${ASF_USERNAME}      # Or set directly
    password: ${ASF_PASSWORD}
  copernicus:
    username: ${CDSE_USERNAME}
    password: ${CDSE_PASSWORD}

# Default parameters
defaults:
  # Data source: 'asf' or 'copernicus'
  download_source: asf

  # DEM source: 'copernicus', 'srtm', 'nasadem'
  dem_source: copernicus

  # Number of parallel downloads
  n_parallel: 4

  # Sentinel-1 search parameters
  platform: S1A          # S1A, S1B, or S1 (both)
  beam_mode: IW          # IW, EW, SM
  polarization: VV       # VV, VH, VV+VH

# ISCE2 processing parameters
isce2:
  # Path to ISCE2 (auto-detected if not set)
  path: null

  # Multi-looking
  azimuth_looks: 3
  range_looks: 9

  # Goldstein filter strength
  filter_strength: 0.5

  # Number of connections for geocoding
  num_connections: 3

# Output settings
output:
  crs: EPSG:4326
  format: GTiff
"""

    with open(output_path, 'w') as f:
        f.write(example)

    logger.info(f"Created example configuration: {output_path}")


def load_dotenv(env_path: str = None) -> None:
    """Load environment variables from .env file."""
    if env_path is None:
        # Check common locations
        locations = [
            '.env',
            '.insar_preproc.env',
            os.path.expanduser('~/.insar_preproc.env'),
        ]
        for loc in locations:
            if os.path.exists(loc):
                env_path = loc
                break

    if env_path and os.path.exists(env_path):
        try:
            from dotenv import load_dotenv as _load_dotenv
            _load_dotenv(env_path)
            logger.info(f"Loaded environment from {env_path}")
        except ImportError:
            # Manual parsing
            with open(env_path) as f:
                for line in f:
                    line = line.strip()
                    if line and not line.startswith('#') and '=' in line:
                        key, value = line.split('=', 1)
                        os.environ[key.strip()] = value.strip()
