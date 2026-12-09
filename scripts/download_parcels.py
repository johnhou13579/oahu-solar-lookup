"""Download official Oahu TMK parcel centroids (State of Hawaii GIS) for the map.

Usage:  python scripts/download_parcels.py
Then re-run `python scripts/ingest.py --skip-download` to load them into permits.db.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from oahu_solar.parcels import download_parcel_centroids  # noqa: E402

if __name__ == "__main__":
    download_parcel_centroids()
