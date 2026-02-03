# Installation Guide

## Quick Install

```bash
# Create environment
conda create -n insar_preproc python=3.10
conda activate insar_preproc

# Install ISCE2 (required for SLC coregistration)
conda install -c conda-forge isce2

# Install GDAL
conda install -c conda-forge gdal

# Clone and install this package
git clone https://github.com/yannchemin/insar_preprocessing.git
cd insar_preprocessing
pip install -e .
```

## Detailed Installation

### 1. ISCE2 Installation

ISCE2 is required for SLC co-registration. The easiest method is conda:

```bash
conda install -c conda-forge isce2
```

Verify installation:
```bash
python -c "import isce; print(isce.__file__)"
which stackSentinel.py
```

### 2. GDAL Installation

```bash
# Via conda (recommended)
conda install -c conda-forge gdal

# Via apt (Ubuntu)
sudo apt install gdal-bin libgdal-dev
pip install GDAL==$(gdal-config --version)
```

### 3. Package Installation

```bash
pip install -e .
```

### 4. Credentials Setup

Create `~/.insar_preproc.env`:

```bash
# ASF DAAC (NASA Earthdata)
ASF_USERNAME=your_earthdata_username
ASF_PASSWORD=your_earthdata_password

# Copernicus Data Space (optional)
CDSE_USERNAME=your_copernicus_username
CDSE_PASSWORD=your_copernicus_password
```

Or export as environment variables:
```bash
export ASF_USERNAME=your_username
export ASF_PASSWORD=your_password
```

### 5. Verify Installation

```bash
insar-preproc status
```

## Getting Credentials

### NASA Earthdata (for ASF)

1. Register at: https://urs.earthdata.nasa.gov/
2. Use these credentials for ASF downloads

### Copernicus Data Space

1. Register at: https://dataspace.copernicus.eu/
2. Use these credentials for Copernicus downloads

## Troubleshooting

### ISCE2 not found

```bash
# Reinstall via conda
conda install -c conda-forge isce2 --force-reinstall

# Or install from source
git clone https://github.com/isce-framework/isce2.git
cd isce2
python setup.py install
```

### GDAL version mismatch

```bash
pip uninstall GDAL
pip install GDAL==$(gdal-config --version) --no-cache-dir
```

### Permission denied for downloads

Check credentials are set correctly:
```bash
python -c "import os; print(os.getenv('ASF_USERNAME'))"
```
