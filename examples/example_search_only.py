#!/usr/bin/env python3
"""
Example: Search for Sentinel-1 data without downloading.

This script demonstrates how to search for available Sentinel-1 SLC
products over an area of interest and analyze the results.

Usage:
    python example_search_only.py
"""

import json
from datetime import datetime
from collections import Counter

from insar_preprocessing import S1Searcher


def main():
    """Search and analyze available Sentinel-1 data."""

    # Define search parameters
    bbox = (-3.0, 38.0, -2.0, 39.0)  # Spain test site
    start_date = '2020-01-01'
    end_date = '2020-12-31'

    print("="*60)
    print("Sentinel-1 Data Search")
    print("="*60)
    print(f"Bounding box: {bbox}")
    print(f"Date range: {start_date} to {end_date}")
    print()

    # Initialize searcher
    searcher = S1Searcher(source='asf')

    # Search for data
    print("Searching ASF DAAC...")
    results = searcher.search(
        bbox=bbox,
        start_date=start_date,
        end_date=end_date,
        beam_mode='IW',
        product_type='SLC'
    )

    print(f"\nFound {len(results)} products\n")

    if not results:
        print("No products found.")
        return

    # Analyze results
    print("-"*60)
    print("Analysis of Search Results")
    print("-"*60)

    # Count by platform
    platforms = Counter(r.platform for r in results)
    print("\nBy Platform:")
    for platform, count in platforms.items():
        print(f"  {platform}: {count} products")

    # Count by polarization
    polarizations = Counter(r.polarization for r in results)
    print("\nBy Polarization:")
    for pol, count in polarizations.items():
        print(f"  {pol}: {count} products")

    # Count by relative orbit
    orbits = Counter(r.relative_orbit for r in results)
    print(f"\nBy Relative Orbit ({len(orbits)} different orbits):")
    for orbit, count in sorted(orbits.items(), key=lambda x: -x[1])[:5]:
        print(f"  Orbit {orbit}: {count} products")

    # Temporal distribution
    months = Counter(r.acquisition_date.strftime('%Y-%m') for r in results)
    print("\nTemporal Distribution:")
    for month, count in sorted(months.items()):
        print(f"  {month}: {count} products")

    # Total size
    total_size_gb = sum(r.size_mb for r in results) / 1024
    print(f"\nTotal data size: {total_size_gb:.1f} GB")

    # Show first few results
    print("\n" + "-"*60)
    print("First 5 Products")
    print("-"*60)

    for r in results[:5]:
        print(f"\n  Product: {r.product_id}")
        print(f"  Date: {r.acquisition_date.strftime('%Y-%m-%d %H:%M:%S')}")
        print(f"  Platform: {r.platform}")
        print(f"  Orbit: {r.relative_orbit}")
        print(f"  Size: {r.size_mb:.0f} MB")

    # Save results to JSON
    output_file = 'search_results.json'
    results_dict = [r.to_dict() for r in results]

    with open(output_file, 'w') as f:
        json.dump(results_dict, f, indent=2, default=str)

    print(f"\n\nResults saved to: {output_file}")

    # Recommendations
    print("\n" + "="*60)
    print("Recommendations")
    print("="*60)

    best_orbit = max(orbits.items(), key=lambda x: x[1])
    print(f"\n1. Best orbit for time series: {best_orbit[0]} ({best_orbit[1]} acquisitions)")

    vv_count = sum(1 for r in results if 'VV' in r.polarization)
    print(f"2. VV polarization available: {vv_count} products (recommended for soil moisture)")

    s1a_count = platforms.get('S1A', 0)
    s1b_count = platforms.get('S1B', 0)
    print(f"3. Platform distribution: S1A={s1a_count}, S1B={s1b_count}")

    print("\nTo download, run:")
    print(f"  insar-preproc download --input {output_file} --output-dir ./SLCs")


if __name__ == '__main__':
    main()
