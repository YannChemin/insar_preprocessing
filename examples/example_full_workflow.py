#!/usr/bin/env python3
"""
Full workflow example for InSAR preprocessing.

This script demonstrates the complete preprocessing pipeline:
1. Search for Sentinel-1 SLC data
2. Download SLC products
3. Download DEM
4. Fetch orbit files
5. Run ISCE2 preprocessing
6. Convert to GeoTIFF

Usage:
    python example_full_workflow.py
"""

import logging
from pathlib import Path
from datetime import datetime

from insar_preprocessing import (
    S1Searcher,
    S1Downloader,
    DEMDownloader,
    OrbitDownloader,
    ISCE2Processor,
    SLCConverter
)

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)


def main():
    """Run complete preprocessing workflow."""

    # =========================================================================
    # Configuration
    # =========================================================================

    # Area of Interest (west, south, east, north)
    bbox = (-3.0, 38.0, -2.0, 39.0)

    # Time range
    start_date = '2020-01-01'
    end_date = '2020-06-30'

    # Output directories
    base_dir = Path('./preprocessing_output')
    slc_dir = base_dir / 'SLCs'
    dem_dir = base_dir / 'DEM'
    orbit_dir = base_dir / 'orbits'
    isce_dir = base_dir / 'coregistered'
    geotiff_dir = base_dir / 'geotiff_stack'

    # Create directories
    for d in [slc_dir, dem_dir, orbit_dir, isce_dir, geotiff_dir]:
        d.mkdir(parents=True, exist_ok=True)

    # =========================================================================
    # Step 1: Search for Sentinel-1 data
    # =========================================================================

    logger.info("Step 1: Searching for Sentinel-1 SLC data...")

    searcher = S1Searcher(source='asf')
    results = searcher.search(
        bbox=bbox,
        start_date=start_date,
        end_date=end_date,
        platform='S1A',          # S1A, S1B, or both (None)
        beam_mode='IW',          # Interferometric Wide swath
        polarization='VV',       # VV polarization
        product_type='SLC'       # Single Look Complex
    )

    logger.info(f"Found {len(results)} products")

    if not results:
        logger.error("No products found. Check your search parameters.")
        return

    # Filter to single relative orbit (consistent geometry)
    orbits = set(r.relative_orbit for r in results)
    logger.info(f"Available relative orbits: {orbits}")

    # Select orbit with most acquisitions
    orbit_counts = {orb: sum(1 for r in results if r.relative_orbit == orb)
                   for orb in orbits}
    selected_orbit = max(orbit_counts, key=orbit_counts.get)
    logger.info(f"Selected relative orbit {selected_orbit} ({orbit_counts[selected_orbit]} acquisitions)")

    results = [r for r in results if r.relative_orbit == selected_orbit]

    # =========================================================================
    # Step 2: Download SLC data
    # =========================================================================

    logger.info("Step 2: Downloading SLC products...")

    downloader = S1Downloader(source='asf')

    # Download with parallel connections
    downloaded = downloader.download(
        results,
        output_dir=slc_dir,
        parallel=4,
        skip_existing=True
    )

    logger.info(f"Downloaded {len(downloaded)} SLC products")

    # =========================================================================
    # Step 3: Download DEM
    # =========================================================================

    logger.info("Step 3: Downloading DEM...")

    # Expand bbox slightly for DEM (needed for processing margin)
    dem_bbox = (
        bbox[0] - 0.5,
        bbox[1] - 0.5,
        bbox[2] + 0.5,
        bbox[3] + 0.5
    )

    dem_downloader = DEMDownloader(source='copernicus')
    dem_path = dem_downloader.download(
        dem_bbox,
        output_dir=dem_dir,
        resolution='1arc'  # 1 arc-second (~30m)
    )

    logger.info(f"DEM saved to: {dem_path}")

    # =========================================================================
    # Step 4: Download orbit files
    # =========================================================================

    logger.info("Step 4: Downloading precise orbit files...")

    orbit_downloader = OrbitDownloader()
    orbits = orbit_downloader.download_for_products(
        results,
        output_dir=orbit_dir,
        orbit_type='POE'  # Precise Orbit Ephemerides
    )

    logger.info(f"Downloaded {len(orbits)} orbit files")

    # =========================================================================
    # Step 5: Run ISCE2 processing
    # =========================================================================

    logger.info("Step 5: Running ISCE2 stack processing...")

    processor = ISCE2Processor()

    # Check ISCE2 availability
    if not processor.check_installation():
        logger.error("ISCE2 not found. Please install ISCE2 first.")
        return

    # Select reference date (middle of stack or specific date)
    processor.create_stack(
        slc_dir=slc_dir,
        dem_path=dem_path,
        orbit_dir=orbit_dir,
        output_dir=isce_dir,
        bbox=bbox,
        reference='auto',        # Auto-select reference
        num_connections=3,       # Connections for network
        azimuth_looks=3,         # Azimuth multi-looking
        range_looks=9,           # Range multi-looking
        filter_strength=0.5,     # Goldstein filter strength
        num_workers=4            # Parallel processing
    )

    logger.info("ISCE2 processing complete")

    # =========================================================================
    # Step 6: Convert to GeoTIFF
    # =========================================================================

    logger.info("Step 6: Converting to GeoTIFF...")

    converter = SLCConverter()
    converted = converter.to_geotiff(
        input_dir=isce_dir,
        output_dir=geotiff_dir,
        output_type='complex',   # complex, amplitude, or phase
        multi_look=True,         # Apply multi-looking
        looks_azimuth=3,
        looks_range=9
    )

    logger.info(f"Converted {len(converted)} SLC files to GeoTIFF")

    # =========================================================================
    # Summary
    # =========================================================================

    logger.info("\n" + "="*60)
    logger.info("PREPROCESSING COMPLETE")
    logger.info("="*60)
    logger.info(f"SLC products:     {slc_dir}")
    logger.info(f"DEM:              {dem_path}")
    logger.info(f"Orbits:           {orbit_dir}")
    logger.info(f"Coregistered:     {isce_dir}")
    logger.info(f"GeoTIFF stack:    {geotiff_dir}")
    logger.info("="*60)
    logger.info("\nReady for soil moisture processing!")


if __name__ == '__main__':
    main()
