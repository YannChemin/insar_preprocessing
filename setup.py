"""Setup script for InSAR Preprocessing package."""

from setuptools import setup, find_packages
import os

here = os.path.abspath(os.path.dirname(__file__))

with open(os.path.join(here, 'README.md'), encoding='utf-8') as f:
    long_description = f.read()

with open(os.path.join(here, 'requirements.txt'), encoding='utf-8') as f:
    requirements = [
        line.strip()
        for line in f
        if line.strip() and not line.startswith('#')
    ]

setup(
    name='insar-preprocessing',
    version='1.0.0',
    author='Yann Chemin',
    author_email='dr.yann.chemin@gmail.com',
    description='Sentinel-1 data acquisition and ISCE2 preprocessing for InSAR soil moisture',
    long_description=long_description,
    long_description_content_type='text/markdown',
    url='https://github.com/yannchemin/insar_preprocessing',
    classifiers=[
        'Development Status :: 4 - Beta',
        'Intended Audience :: Science/Research',
        'Topic :: Scientific/Engineering :: GIS',
        'License :: OSI Approved :: The Unlicense (Unlicense)',
        'Programming Language :: Python :: 3',
        'Programming Language :: Python :: 3.8',
        'Programming Language :: Python :: 3.9',
        'Programming Language :: Python :: 3.10',
        'Programming Language :: Python :: 3.11',
    ],
    keywords='sentinel-1, isce2, insar, preprocessing, soil moisture, sar',
    package_dir={'insar_preprocessing': 'src'},
    packages=['insar_preprocessing'],
    python_requires='>=3.8',
    install_requires=requirements,
    entry_points={
        'console_scripts': [
            'insar-preproc=insar_preprocessing.cli:main',
        ],
    },
)
