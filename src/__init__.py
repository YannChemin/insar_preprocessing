"""
InSAR Preprocessing Package

Tools for acquiring and preprocessing Sentinel-1 SLC data for
InSAR-based soil moisture retrieval.
"""

__version__ = "1.0.0"
__author__ = "Yann Chemin"
__email__ = "dr.yann.chemin@gmail.com"

from .search import S1Searcher
from .download import S1Downloader, DEMDownloader, OrbitDownloader
from .isce2_processor import ISCE2Processor
from .converter import SLCConverter
from .config import Config

__all__ = [
    "S1Searcher",
    "S1Downloader",
    "DEMDownloader",
    "OrbitDownloader",
    "ISCE2Processor",
    "SLCConverter",
    "Config",
]
