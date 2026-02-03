"""
ISCE2-based SLC stack processing.

Wraps ISCE2's stackSentinel.py workflow for co-registering
Sentinel-1 SLC stacks.
"""

import os
import sys
import json
import shutil
import logging
import subprocess
from datetime import datetime
from typing import List, Optional, Dict, Any, Tuple
from pathlib import Path

logger = logging.getLogger(__name__)


class ISCE2Processor:
    """
    ISCE2 stack processing wrapper.

    Automates the ISCE2 stackSentinel.py workflow for creating
    co-registered SLC stacks from Sentinel-1 data.

    Example:
        >>> processor = ISCE2Processor()
        >>> processor.create_stack(
        ...     slc_dir='./SLCs',
        ...     dem_path='./DEM/dem.wgs84',
        ...     output_dir='./coregistered'
        ... )
    """

    def __init__(
        self,
        isce2_path: Optional[str] = None,
        num_process: int = 4
    ):
        """
        Initialize ISCE2 processor.

        Args:
            isce2_path: Path to ISCE2 installation (auto-detect if None)
            num_process: Number of parallel processes
        """
        self.isce2_path = isce2_path or self._find_isce2()
        self.num_process = num_process

        if self.isce2_path is None:
            raise RuntimeError(
                "ISCE2 not found. Install with: conda install -c conda-forge isce2"
            )

        # Add ISCE2 to path
        self._setup_environment()

    def _find_isce2(self) -> Optional[str]:
        """Find ISCE2 installation."""
        try:
            import isce
            return os.path.dirname(isce.__file__)
        except ImportError:
            pass

        # Check common locations
        common_paths = [
            os.path.expanduser("~/isce2"),
            "/opt/isce2",
            os.path.expanduser("~/tools/isce2"),
            os.path.expanduser("~/.local/share/isce2"),
        ]

        for path in common_paths:
            if os.path.exists(path):
                return path

        # Try to find via which
        try:
            result = subprocess.run(
                ['which', 'stackSentinel.py'],
                capture_output=True, text=True
            )
            if result.returncode == 0:
                return os.path.dirname(os.path.dirname(result.stdout.strip()))
        except Exception:
            pass

        return None

    def _setup_environment(self) -> None:
        """Setup ISCE2 environment variables."""
        isce_home = os.path.dirname(self.isce2_path)

        os.environ['ISCE_HOME'] = isce_home
        os.environ['ISCE_STACK'] = os.path.join(isce_home, 'share', 'isce2', 'stack')

        # Add to Python path
        if self.isce2_path not in sys.path:
            sys.path.insert(0, self.isce2_path)

        # Add applications to PATH
        apps_path = os.path.join(isce_home, 'share', 'isce2', 'topsStack')
        if apps_path not in os.environ.get('PATH', ''):
            os.environ['PATH'] = f"{apps_path}:{os.environ.get('PATH', '')}"

        logger.info(f"ISCE2 environment configured: {isce_home}")

    def create_stack(
        self,
        slc_dir: str,
        dem_path: str,
        output_dir: str,
        orbit_dir: Optional[str] = None,
        aux_dir: Optional[str] = None,
        reference: str = 'auto',
        bbox: Optional[Tuple[float, float, float, float]] = None,
        polarization: str = 'vv',
        swaths: str = '1 2 3',
        azimuth_looks: int = 3,
        range_looks: int = 9,
        filter_strength: float = 0.5,
        use_gpu: bool = False,
        coregistration: str = 'NESD',
        workflow: str = 'interferogram',
    ) -> str:
        """
        Create co-registered SLC stack using ISCE2.

        Args:
            slc_dir: Directory containing Sentinel-1 SLC zip files
            dem_path: Path to DEM file (ENVI format)
            output_dir: Output directory for stack
            orbit_dir: Directory containing orbit files (auto-download if None)
            aux_dir: Auxiliary data directory
            reference: Reference date ('auto' or YYYYMMDD)
            bbox: Bounding box (S, N, W, E) for processing subset
            polarization: Polarization to process ('vv', 'vh', 'vv vh')
            swaths: Subswaths to process ('1', '2', '3', or combinations)
            azimuth_looks: Number of azimuth looks
            range_looks: Number of range looks
            filter_strength: Goldstein filter strength (0-1)
            use_gpu: Use GPU acceleration if available
            coregistration: Coregistration method ('geometry', 'NESD')
            workflow: Processing workflow ('slc', 'interferogram', 'correlation')

        Returns:
            Path to stack configuration file
        """
        os.makedirs(output_dir, exist_ok=True)

        # Find SLC files
        slc_files = self._find_slc_files(slc_dir)
        if len(slc_files) < 2:
            raise ValueError(f"Need at least 2 SLC files, found {len(slc_files)}")

        logger.info(f"Found {len(slc_files)} SLC files")

        # Select reference
        if reference == 'auto':
            reference = self._select_reference(slc_files)
        logger.info(f"Reference acquisition: {reference}")

        # Create run files using stackSentinel.py
        config_dir = os.path.join(output_dir, 'configs')
        os.makedirs(config_dir, exist_ok=True)

        # Build command
        cmd = self._build_stack_command(
            slc_dir=slc_dir,
            orbit_dir=orbit_dir or os.path.join(output_dir, 'orbits'),
            aux_dir=aux_dir,
            work_dir=output_dir,
            dem_path=dem_path,
            reference=reference,
            bbox=bbox,
            polarization=polarization,
            swaths=swaths,
            azimuth_looks=azimuth_looks,
            range_looks=range_looks,
            filter_strength=filter_strength,
            use_gpu=use_gpu,
            coregistration=coregistration,
            workflow=workflow,
            num_process=self.num_process,
        )

        logger.info(f"Running stackSentinel.py...")
        logger.debug(f"Command: {' '.join(cmd)}")

        # Execute
        result = subprocess.run(
            cmd,
            cwd=output_dir,
            capture_output=True,
            text=True
        )

        if result.returncode != 0:
            logger.error(f"stackSentinel.py failed:\n{result.stderr}")
            raise RuntimeError("Stack creation failed")

        logger.info("Stack configuration created successfully")

        # Run the processing steps
        self._run_stack(output_dir)

        return os.path.join(output_dir, 'stack.json')

    def _find_slc_files(self, slc_dir: str) -> List[str]:
        """Find all SLC zip files in directory."""
        slc_files = []

        for f in os.listdir(slc_dir):
            if f.endswith('.zip') and 'SLC' in f.upper():
                slc_files.append(os.path.join(slc_dir, f))
            elif f.endswith('.SAFE') and os.path.isdir(os.path.join(slc_dir, f)):
                slc_files.append(os.path.join(slc_dir, f))

        return sorted(slc_files)

    def _select_reference(self, slc_files: List[str]) -> str:
        """
        Select reference acquisition.

        Strategy: Select middle acquisition by date.
        """
        # Extract dates from filenames
        dates = []
        for f in slc_files:
            basename = os.path.basename(f)
            # S1A_IW_SLC__1SDV_YYYYMMDDTHHMMSS_...
            try:
                date_str = basename.split('_')[4][:8]
                dates.append(date_str)
            except (IndexError, ValueError):
                continue

        if not dates:
            raise ValueError("Could not extract dates from SLC filenames")

        # Sort and select middle
        dates.sort()
        middle_idx = len(dates) // 2
        reference = dates[middle_idx]

        return reference

    def _build_stack_command(
        self,
        slc_dir: str,
        orbit_dir: str,
        aux_dir: Optional[str],
        work_dir: str,
        dem_path: str,
        reference: str,
        bbox: Optional[Tuple[float, float, float, float]],
        polarization: str,
        swaths: str,
        azimuth_looks: int,
        range_looks: int,
        filter_strength: float,
        use_gpu: bool,
        coregistration: str,
        workflow: str,
        num_process: int,
    ) -> List[str]:
        """Build stackSentinel.py command."""
        cmd = [
            'stackSentinel.py',
            '-s', slc_dir,
            '-o', orbit_dir,
            '-w', work_dir,
            '-d', dem_path,
            '-m', reference,
            '-p', polarization,
            '-W', workflow,
            '-C', coregistration,
            '-a', str(azimuth_looks),
            '-r', str(range_looks),
            '-f', str(filter_strength),
            '--num_proc', str(num_process),
        ]

        # Optional arguments
        if aux_dir:
            cmd.extend(['-A', aux_dir])

        if bbox:
            # ISCE2 expects: S N W E
            cmd.extend(['-b', f"{bbox[0]} {bbox[1]} {bbox[2]} {bbox[3]}"])

        if swaths != '1 2 3':
            cmd.extend(['--swaths', swaths])

        if use_gpu:
            cmd.append('--useGPU')

        return cmd

    def _run_stack(self, work_dir: str) -> None:
        """Run all processing steps in the stack."""
        run_dir = os.path.join(work_dir, 'run_files')

        if not os.path.exists(run_dir):
            logger.warning("No run_files directory found")
            return

        # Find run files in order
        run_files = sorted([
            f for f in os.listdir(run_dir)
            if f.startswith('run_')
        ])

        logger.info(f"Running {len(run_files)} processing steps...")

        for run_file in run_files:
            run_path = os.path.join(run_dir, run_file)

            logger.info(f"Running: {run_file}")

            result = subprocess.run(
                ['bash', run_path],
                cwd=work_dir,
                capture_output=True,
                text=True
            )

            if result.returncode != 0:
                logger.error(f"Step {run_file} failed:\n{result.stderr}")
                raise RuntimeError(f"Processing step failed: {run_file}")

            logger.info(f"Completed: {run_file}")

        logger.info("All processing steps completed")

    def get_coregistered_slcs(self, work_dir: str) -> List[Dict[str, Any]]:
        """
        Get list of co-registered SLC files from stack.

        Args:
            work_dir: ISCE2 working directory

        Returns:
            List of dicts with 'date', 'path', 'bursts' info
        """
        merged_dir = os.path.join(work_dir, 'merged', 'SLC')

        if not os.path.exists(merged_dir):
            logger.warning("Merged SLC directory not found")
            return []

        slcs = []

        for date_dir in sorted(os.listdir(merged_dir)):
            date_path = os.path.join(merged_dir, date_dir)

            if os.path.isdir(date_path):
                # Find SLC files
                slc_file = os.path.join(date_path, f'{date_dir}.slc.full')
                if os.path.exists(slc_file):
                    slcs.append({
                        'date': date_dir,
                        'path': slc_file,
                        'vrt': slc_file + '.vrt' if os.path.exists(slc_file + '.vrt') else None,
                    })

        logger.info(f"Found {len(slcs)} co-registered SLCs")
        return slcs


class ISCE2Runner:
    """
    Simple wrapper for running ISCE2 commands.

    For cases where you want more control over individual steps.
    """

    @staticmethod
    def run_command(
        cmd: List[str],
        work_dir: str = '.',
        env: Optional[Dict[str, str]] = None
    ) -> subprocess.CompletedProcess:
        """
        Run an ISCE2 command.

        Args:
            cmd: Command and arguments
            work_dir: Working directory
            env: Additional environment variables

        Returns:
            CompletedProcess result
        """
        full_env = os.environ.copy()
        if env:
            full_env.update(env)

        logger.info(f"Running: {' '.join(cmd)}")

        result = subprocess.run(
            cmd,
            cwd=work_dir,
            env=full_env,
            capture_output=True,
            text=True
        )

        if result.returncode != 0:
            logger.error(f"Command failed:\n{result.stderr}")

        return result

    @staticmethod
    def create_dem_xml(dem_path: str) -> str:
        """
        Create ISCE2 XML metadata file for DEM.

        Args:
            dem_path: Path to DEM file

        Returns:
            Path to created XML file
        """
        from osgeo import gdal

        ds = gdal.Open(dem_path)
        if ds is None:
            raise IOError(f"Could not open DEM: {dem_path}")

        width = ds.RasterXSize
        height = ds.RasterYSize
        gt = ds.GetGeoTransform()

        # Get data type
        band = ds.GetRasterBand(1)
        dtype_map = {
            gdal.GDT_Byte: 'BYTE',
            gdal.GDT_Int16: 'SHORT',
            gdal.GDT_Int32: 'INT',
            gdal.GDT_Float32: 'FLOAT',
            gdal.GDT_Float64: 'DOUBLE',
        }
        dtype = dtype_map.get(band.DataType, 'FLOAT')

        ds = None

        # Create XML
        xml_content = f"""<imageFile>
    <property name="BYTE_ORDER">l</property>
    <property name="DATA_TYPE">{dtype}</property>
    <property name="FILE_NAME">{dem_path}</property>
    <property name="IMAGE_TYPE">dem</property>
    <property name="LENGTH">{height}</property>
    <property name="NUMBER_BANDS">1</property>
    <property name="SCHEME">BIP</property>
    <property name="WIDTH">{width}</property>
    <property name="FIRST_LATITUDE">{gt[3]}</property>
    <property name="DELTA_LATITUDE">{gt[5]}</property>
    <property name="FIRST_LONGITUDE">{gt[0]}</property>
    <property name="DELTA_LONGITUDE">{gt[1]}</property>
    <property name="REFERENCE">WGS84</property>
</imageFile>
"""

        xml_path = dem_path + '.xml'
        with open(xml_path, 'w') as f:
            f.write(xml_content)

        logger.info(f"Created DEM XML: {xml_path}")
        return xml_path


def check_isce2_installation() -> Dict[str, Any]:
    """
    Check ISCE2 installation status.

    Returns:
        Dictionary with installation details
    """
    info = {
        'installed': False,
        'path': None,
        'version': None,
        'applications': [],
    }

    try:
        import isce
        info['installed'] = True
        info['path'] = os.path.dirname(isce.__file__)
        info['version'] = getattr(isce, '__version__', 'unknown')

        # Check for key applications
        apps_to_check = [
            'stackSentinel.py',
            'topsApp.py',
            'stripmapApp.py',
            'geocodeGdal.py',
        ]

        isce_home = os.path.dirname(info['path'])
        apps_path = os.path.join(isce_home, 'share', 'isce2')

        for app in apps_to_check:
            # Check in topsStack and other directories
            for subdir in ['topsStack', 'stripmapStack', '']:
                app_path = os.path.join(apps_path, subdir, app)
                if os.path.exists(app_path):
                    info['applications'].append(app)
                    break

    except ImportError:
        pass

    return info
