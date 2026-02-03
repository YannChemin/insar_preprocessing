# InSAR Preprocessing Pipeline

A Python toolkit for acquiring and preprocessing Sentinel-1 SLC data for InSAR soil moisture retrieval. This package automates:

1. **Data Discovery** - Search for Sentinel-1 SLC products over an area of interest
2. **Data Download** - Download from ASF DAAC or Copernicus Data Space
3. **DEM Acquisition** - Download and prepare DEM data (Copernicus DEM, SRTM)
4. **Orbit Files** - Fetch precise orbit files (POE/RES)
5. **ISCE2 Processing** - Co-register SLC stack using ISCE2
6. **Format Conversion** - Convert to GeoTIFF for soil moisture processing

## Overview

```
┌─────────────────────────────────────────────────────────────────┐
│                    InSAR Preprocessing Pipeline                  │
└─────────────────────────────────────────────────────────────────┘
                              │
           ┌──────────────────┼──────────────────┐
           ▼                  ▼                  ▼
    ┌─────────────┐    ┌─────────────┐    ┌─────────────┐
    │  Sentinel-1 │    │     DEM     │    │   Orbits    │
    │   Search    │    │  Download   │    │  Download   │
    └──────┬──────┘    └──────┬──────┘    └──────┬──────┘
           │                  │                  │
           ▼                  │                  │
    ┌─────────────┐           │                  │
    │  Download   │           │                  │
    │   SLCs      │           │                  │
    └──────┬──────┘           │                  │
           │                  │                  │
           └──────────────────┼──────────────────┘
                              │
                              ▼
                    ┌─────────────────┐
                    │  ISCE2 Stack    │
                    │  Processing     │
                    │ (stackSentinel) │
                    └────────┬────────┘
                             │
                             ▼
                    ┌─────────────────┐
                    │  Co-registered  │
                    │   SLC Stack     │
                    └────────┬────────┘
                             │
                             ▼
                    ┌─────────────────┐
                    │   Convert to    │
                    │    GeoTIFF      │
                    └────────┬────────┘
                             │
                             ▼
                    ┌─────────────────┐
                    │  Ready for SM   │
                    │   Processing    │
                    └─────────────────┘
```

## Installation

```bash
# Clone repository
git clone https://github.com/yannchemin/insar_preprocessing.git
cd insar_preprocessing

# Create environment
python -m venv venv
source venv/bin/activate

# Install dependencies
pip install -r requirements.txt

# Install package
pip install -e .
```

### ISCE2 Installation

ISCE2 is required for SLC co-registration:

```bash
# Using conda (recommended)
conda install -c conda-forge isce2

# Verify installation
python -c "import isce; print(isce.__file__)"
```

## Configuration

Create a configuration file or use environment variables:

```bash
# ~/.insar_preproc.env
ASF_USERNAME=your_asf_username
ASF_PASSWORD=your_asf_password
CDSE_USERNAME=your_copernicus_username
CDSE_PASSWORD=your_copernicus_password
```

Or create `config.yaml`:

```yaml
credentials:
  asf:
    username: ${ASF_USERNAME}
    password: ${ASF_PASSWORD}
  copernicus:
    username: ${CDSE_USERNAME}
    password: ${CDSE_PASSWORD}

defaults:
  dem_source: copernicus  # copernicus, srtm
  download_source: asf    # asf, copernicus
  n_parallel: 4
```

## Quick Start

### Command Line

```bash
# 1. Search for available data
insar-preproc search \
    --bbox -3.0 38.0 -2.0 39.0 \
    --start 2020-01-01 \
    --end 2020-12-31 \
    --output search_results.json

# 2. Download SLC data
insar-preproc download \
    --input search_results.json \
    --output-dir ./SLCs \
    --parallel 4

# 3. Download DEM
insar-preproc dem \
    --bbox -3.0 38.0 -2.0 39.0 \
    --output-dir ./DEM \
    --source copernicus

# 4. Run ISCE2 preprocessing
insar-preproc isce2 \
    --slc-dir ./SLCs \
    --dem-dir ./DEM \
    --output-dir ./coregistered \
    --reference auto

# 5. Convert to GeoTIFF
insar-preproc convert \
    --input-dir ./coregistered \
    --output-dir ./geotiff_stack
```

### Python API

```python
from insar_preprocessing import (
    S1Searcher,
    S1Downloader,
    DEMDownloader,
    ISCE2Processor,
    SLCConverter
)

# Define AOI
bbox = (-3.0, 38.0, -2.0, 39.0)  # (west, south, east, north)

# Search for Sentinel-1 data
searcher = S1Searcher()
results = searcher.search(
    bbox=bbox,
    start_date='2020-01-01',
    end_date='2020-12-31',
    platform='S1A',
    beam_mode='IW',
    polarization='VV'
)

print(f"Found {len(results)} products")

# Download SLCs
downloader = S1Downloader(source='asf')
downloader.download(results, output_dir='./SLCs', parallel=4)

# Download DEM
dem_downloader = DEMDownloader(source='copernicus')
dem_path = dem_downloader.download(bbox, output_dir='./DEM')

# Run ISCE2 processing
processor = ISCE2Processor()
processor.create_stack(
    slc_dir='./SLCs',
    dem_path=dem_path,
    output_dir='./coregistered',
    reference='auto'  # or specific date
)

# Convert to GeoTIFF
converter = SLCConverter()
converter.to_geotiff('./coregistered', './geotiff_stack')
```

## Data Sources

### Sentinel-1 SLC

| Source | Coverage | Registration |
|--------|----------|--------------|
| [ASF DAAC](https://search.asf.alaska.edu/) | Global | Free (NASA Earthdata) |
| [Copernicus Data Space](https://dataspace.copernicus.eu/) | Global | Free (Copernicus) |

### DEM

| Source | Resolution | Coverage |
|--------|------------|----------|
| Copernicus DEM | 30m / 90m | Global |
| SRTM | 30m / 90m | ±60° latitude |
| NASADEM | 30m | ±60° latitude |

## Output Structure

```
project/
├── SLCs/                      # Downloaded Sentinel-1 SLCs
│   ├── S1A_IW_SLC__1SDV_20200101T...
│   ├── S1A_IW_SLC__1SDV_20200113T...
│   └── ...
├── DEM/                       # DEM data
│   ├── dem.wgs84
│   ├── dem.wgs84.vrt
│   └── dem.wgs84.xml
├── orbits/                    # Precise orbit files
│   ├── S1A_OPER_AUX_POEORB_...
│   └── ...
├── coregistered/              # ISCE2 output
│   ├── reference/
│   ├── secondaries/
│   ├── baselines/
│   ├── interferograms/
│   └── merged/
└── geotiff_stack/             # Final GeoTIFF stack
    ├── 20200101_slc.tif
    ├── 20200113_slc.tif
    └── ...
```

## Requirements

- Python >= 3.8
- ISCE2 >= 2.6.0
- GDAL >= 3.0
- Internet connection for data download
- ~50 GB per year of Sentinel-1 data (single track)

## License

This project is released under the Unlicense - see [LICENSE](LICENSE) for details.

## Acknowledgments

- [ASF DAAC](https://asf.alaska.edu/) for Sentinel-1 data distribution
- [Copernicus](https://www.copernicus.eu/) for Sentinel-1 and DEM data
- [ISCE2](https://github.com/isce-framework/isce2) for InSAR processing
