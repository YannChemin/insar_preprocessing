"""
Command-line interface for InSAR preprocessing.

Provides commands for searching, downloading, and preprocessing
Sentinel-1 data for soil moisture retrieval.
"""

import os
import sys
import logging
from datetime import datetime
from typing import Optional, Tuple
import json

import click

from .config import Config, Credentials, create_example_config, load_dotenv
from .search import S1Searcher, save_search_results, load_search_results
from .download import S1Downloader, DEMDownloader, OrbitDownloader
from .isce2_processor import ISCE2Processor, check_isce2_installation
from .converter import SLCConverter


def setup_logging(level: str, log_file: Optional[str] = None):
    """Configure logging."""
    numeric_level = getattr(logging, level.upper(), logging.INFO)

    handlers = [logging.StreamHandler(sys.stdout)]
    if log_file:
        handlers.append(logging.FileHandler(log_file))

    logging.basicConfig(
        level=numeric_level,
        format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
        handlers=handlers
    )


@click.group()
@click.version_option(version='1.0.0')
@click.option('--config', '-c', type=click.Path(exists=True),
              help='Configuration file path')
@click.option('--log-level', type=click.Choice(['DEBUG', 'INFO', 'WARNING', 'ERROR']),
              default='INFO', help='Logging level')
@click.pass_context
def cli(ctx, config: Optional[str], log_level: str):
    """
    InSAR Preprocessing Pipeline

    Tools for downloading and preprocessing Sentinel-1 data
    for InSAR-based soil moisture retrieval.
    """
    setup_logging(log_level)
    load_dotenv()

    ctx.ensure_object(dict)

    if config:
        ctx.obj['config'] = Config.from_yaml(config)
    else:
        ctx.obj['config'] = Config()


# ============================================================================
# SEARCH COMMAND
# ============================================================================
@cli.command()
@click.option('--bbox', '-b', required=True, type=str,
              help='Bounding box: "west,south,east,north"')
@click.option('--start', '-s', required=True, type=click.DateTime(formats=['%Y-%m-%d']),
              help='Start date (YYYY-MM-DD)')
@click.option('--end', '-e', required=True, type=click.DateTime(formats=['%Y-%m-%d']),
              help='End date (YYYY-MM-DD)')
@click.option('--platform', '-p', default='S1',
              type=click.Choice(['S1', 'S1A', 'S1B']),
              help='Platform')
@click.option('--beam-mode', '-m', default='IW',
              type=click.Choice(['IW', 'EW', 'SM']),
              help='Beam mode')
@click.option('--polarization', default='VV',
              help='Polarization (VV, VH, VV+VH)')
@click.option('--direction', '-d', type=click.Choice(['ascending', 'descending']),
              help='Orbit direction')
@click.option('--orbit', '-o', type=int,
              help='Relative orbit number')
@click.option('--source', default='asf',
              type=click.Choice(['asf', 'copernicus']),
              help='Data source')
@click.option('--output', required=True, type=click.Path(),
              help='Output JSON file')
@click.pass_context
def search(ctx, bbox, start, end, platform, beam_mode, polarization,
           direction, orbit, source, output):
    """
    Search for Sentinel-1 SLC products.

    Example:
        insar-preproc search --bbox "-3.0,38.0,-2.0,39.0" \\
            --start 2020-01-01 --end 2020-12-31 --output results.json
    """
    logger = logging.getLogger(__name__)

    # Parse bbox
    try:
        west, south, east, north = map(float, bbox.split(','))
        bbox_tuple = (west, south, east, north)
    except ValueError:
        click.echo("Invalid bbox format. Use: west,south,east,north", err=True)
        sys.exit(1)

    click.echo(f"Searching for S1 SLC data...")
    click.echo(f"  Bbox: {bbox_tuple}")
    click.echo(f"  Date range: {start.date()} to {end.date()}")

    searcher = S1Searcher(source=source)

    results = searcher.search(
        bbox=bbox_tuple,
        start_date=start,
        end_date=end,
        platform=platform,
        beam_mode=beam_mode,
        polarization=polarization,
        orbit_direction=direction,
        relative_orbit=orbit,
    )

    click.echo(f"\nFound {len(results)} products")

    if results:
        # Show summary by orbit
        orbits = searcher.group_by_orbit(results)
        click.echo(f"\nBy relative orbit:")
        for orbit_num, prods in sorted(orbits.items()):
            click.echo(f"  Orbit {orbit_num}: {len(prods)} acquisitions")

        # Calculate total size
        total_size_gb = sum(p.file_size_gb for p in results)
        click.echo(f"\nTotal download size: {total_size_gb:.1f} GB")

        # Save results
        save_search_results(results, output)
        click.echo(f"\nResults saved to: {output}")


# ============================================================================
# DOWNLOAD COMMAND
# ============================================================================
@cli.command()
@click.option('--input', '-i', 'input_file', required=True, type=click.Path(exists=True),
              help='Search results JSON file')
@click.option('--output-dir', '-o', required=True, type=click.Path(),
              help='Output directory for SLCs')
@click.option('--source', default='asf',
              type=click.Choice(['asf', 'copernicus']),
              help='Download source')
@click.option('--parallel', '-p', default=4, type=int,
              help='Number of parallel downloads')
@click.option('--orbit', type=int,
              help='Download only specific orbit')
@click.option('--max-products', type=int,
              help='Maximum number of products to download')
@click.pass_context
def download(ctx, input_file, output_dir, source, parallel, orbit, max_products):
    """
    Download Sentinel-1 SLC products.

    Example:
        insar-preproc download --input results.json --output-dir ./SLCs
    """
    logger = logging.getLogger(__name__)

    # Load search results
    products = load_search_results(input_file)

    # Filter by orbit if specified
    if orbit:
        searcher = S1Searcher(source=source)
        products = searcher.filter_by_orbit(products, orbit)
        click.echo(f"Filtered to orbit {orbit}: {len(products)} products")

    # Limit products
    if max_products and len(products) > max_products:
        products = products[:max_products]
        click.echo(f"Limited to {max_products} products")

    if not products:
        click.echo("No products to download", err=True)
        sys.exit(1)

    total_size_gb = sum(p.file_size_gb for p in products)
    click.echo(f"Downloading {len(products)} products ({total_size_gb:.1f} GB)")

    # Initialize downloader
    downloader = S1Downloader(source=source)

    try:
        downloader.authenticate()
    except ValueError as e:
        click.echo(f"Authentication failed: {e}", err=True)
        click.echo("\nSet credentials via environment variables:")
        if source == 'asf':
            click.echo("  export ASF_USERNAME=your_username")
            click.echo("  export ASF_PASSWORD=your_password")
        else:
            click.echo("  export CDSE_USERNAME=your_username")
            click.echo("  export CDSE_PASSWORD=your_password")
        sys.exit(1)

    # Download
    downloaded = downloader.download(
        products,
        output_dir=output_dir,
        parallel=parallel,
    )

    click.echo(f"\nDownloaded {len(downloaded)} products to {output_dir}")


# ============================================================================
# DEM COMMAND
# ============================================================================
@cli.command()
@click.option('--bbox', '-b', required=True, type=str,
              help='Bounding box: "west,south,east,north"')
@click.option('--output-dir', '-o', required=True, type=click.Path(),
              help='Output directory')
@click.option('--source', '-s', default='copernicus',
              type=click.Choice(['copernicus', 'srtm', 'nasadem']),
              help='DEM source')
@click.option('--resolution', '-r', default=30, type=int,
              help='Resolution in meters (30 or 90)')
def dem(bbox, output_dir, source, resolution):
    """
    Download DEM data for area of interest.

    Example:
        insar-preproc dem --bbox "-3.0,38.0,-2.0,39.0" --output-dir ./DEM
    """
    # Parse bbox
    try:
        west, south, east, north = map(float, bbox.split(','))
        bbox_tuple = (west, south, east, north)
    except ValueError:
        click.echo("Invalid bbox format. Use: west,south,east,north", err=True)
        sys.exit(1)

    click.echo(f"Downloading {source} DEM ({resolution}m)...")
    click.echo(f"  Bbox: {bbox_tuple}")

    downloader = DEMDownloader(source=source)

    try:
        dem_path = downloader.download(
            bbox_tuple,
            output_dir=output_dir,
            resolution=resolution
        )
        click.echo(f"\nDEM saved to: {dem_path}")
    except Exception as e:
        click.echo(f"DEM download failed: {e}", err=True)
        sys.exit(1)


# ============================================================================
# ISCE2 COMMAND
# ============================================================================
@cli.command()
@click.option('--slc-dir', '-s', required=True, type=click.Path(exists=True),
              help='Directory containing SLC zip files')
@click.option('--dem', '-d', required=True, type=click.Path(exists=True),
              help='DEM file path')
@click.option('--output-dir', '-o', required=True, type=click.Path(),
              help='Output directory')
@click.option('--orbit-dir', type=click.Path(),
              help='Orbit files directory')
@click.option('--reference', '-r', default='auto',
              help='Reference date (YYYYMMDD or "auto")')
@click.option('--bbox', '-b', type=str,
              help='Processing bbox: "south,north,west,east"')
@click.option('--polarization', '-p', default='vv',
              help='Polarization (vv, vh, "vv vh")')
@click.option('--azimuth-looks', '-a', default=3, type=int,
              help='Azimuth looks')
@click.option('--range-looks', default=9, type=int,
              help='Range looks')
@click.option('--num-process', '-n', default=4, type=int,
              help='Number of processes')
def isce2(slc_dir, dem, output_dir, orbit_dir, reference, bbox,
          polarization, azimuth_looks, range_looks, num_process):
    """
    Run ISCE2 stack processing.

    Example:
        insar-preproc isce2 --slc-dir ./SLCs --dem ./DEM/dem.wgs84 \\
            --output-dir ./coregistered
    """
    # Check ISCE2 installation
    isce_info = check_isce2_installation()
    if not isce_info['installed']:
        click.echo("ISCE2 not installed!", err=True)
        click.echo("Install with: conda install -c conda-forge isce2")
        sys.exit(1)

    click.echo(f"ISCE2 found: {isce_info['path']}")
    click.echo(f"Processing SLCs from: {slc_dir}")

    # Parse bbox if provided
    bbox_tuple = None
    if bbox:
        try:
            parts = list(map(float, bbox.split(',')))
            bbox_tuple = tuple(parts)
        except ValueError:
            click.echo("Invalid bbox format", err=True)
            sys.exit(1)

    processor = ISCE2Processor(num_process=num_process)

    try:
        config_path = processor.create_stack(
            slc_dir=slc_dir,
            dem_path=dem,
            output_dir=output_dir,
            orbit_dir=orbit_dir,
            reference=reference,
            bbox=bbox_tuple,
            polarization=polarization,
            azimuth_looks=azimuth_looks,
            range_looks=range_looks,
        )
        click.echo(f"\nStack processing complete!")
        click.echo(f"Configuration: {config_path}")
    except Exception as e:
        click.echo(f"ISCE2 processing failed: {e}", err=True)
        sys.exit(1)


# ============================================================================
# CONVERT COMMAND
# ============================================================================
@cli.command()
@click.option('--input-dir', '-i', required=True, type=click.Path(exists=True),
              help='ISCE2 output directory')
@click.option('--output-dir', '-o', required=True, type=click.Path(),
              help='Output GeoTIFF directory')
@click.option('--geocode/--no-geocode', default=True,
              help='Apply geocoding')
@click.option('--compress', '-c', default='LZW',
              type=click.Choice(['LZW', 'DEFLATE', 'ZSTD', 'NONE']),
              help='Compression')
def convert(input_dir, output_dir, geocode, compress):
    """
    Convert ISCE2 output to GeoTIFF.

    Example:
        insar-preproc convert --input-dir ./coregistered --output-dir ./geotiff_stack
    """
    click.echo(f"Converting ISCE2 output to GeoTIFF...")

    converter = SLCConverter()

    try:
        output_files = converter.to_geotiff(
            isce2_dir=input_dir,
            output_dir=output_dir,
            geocode=geocode,
            compress=compress,
        )
        click.echo(f"\nConverted {len(output_files)} files to {output_dir}")
    except Exception as e:
        click.echo(f"Conversion failed: {e}", err=True)
        sys.exit(1)


# ============================================================================
# INIT-CONFIG COMMAND
# ============================================================================
@cli.command('init-config')
@click.option('--output', '-o', required=True, type=click.Path(),
              help='Output configuration file')
def init_config(output):
    """
    Create example configuration file.

    Example:
        insar-preproc init-config --output config.yaml
    """
    create_example_config(output)
    click.echo(f"Created example configuration: {output}")


# ============================================================================
# STATUS COMMAND
# ============================================================================
@cli.command()
def status():
    """
    Check system status and dependencies.
    """
    click.echo("InSAR Preprocessing Pipeline - System Status")
    click.echo("=" * 50)

    # Check ISCE2
    isce_info = check_isce2_installation()
    if isce_info['installed']:
        click.echo(f"[OK] ISCE2: {isce_info['path']}")
        click.echo(f"     Applications: {', '.join(isce_info['applications'])}")
    else:
        click.echo("[MISSING] ISCE2 not found")

    # Check GDAL
    try:
        from osgeo import gdal
        click.echo(f"[OK] GDAL: {gdal.__version__}")
    except ImportError:
        click.echo("[MISSING] GDAL not found")

    # Check asf_search
    try:
        import asf_search
        click.echo(f"[OK] asf_search: installed")
    except ImportError:
        click.echo("[MISSING] asf_search not found")

    # Check credentials
    creds = Credentials.from_env()
    if creds.validate_asf():
        click.echo("[OK] ASF credentials configured")
    else:
        click.echo("[MISSING] ASF credentials (ASF_USERNAME, ASF_PASSWORD)")

    if creds.validate_cdse():
        click.echo("[OK] Copernicus credentials configured")
    else:
        click.echo("[MISSING] Copernicus credentials (CDSE_USERNAME, CDSE_PASSWORD)")


def main():
    """Main entry point."""
    cli()


if __name__ == '__main__':
    main()
