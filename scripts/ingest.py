"""Download + validate + import the Honolulu building-permit dataset into data/permits.db.

  python scripts/ingest.py                 # first run: download if missing, then build
  python scripts/ingest.py --skip-download # rebuild from the existing local CSV (no network)
  python scripts/ingest.py --refresh       # re-download; replaces permits.db only if the new file validates

Safe to run repeatedly (the DB is rebuilt into a temp file and swapped atomically).
tracker.db (your saved properties, notes, lists) is never touched.
"""
import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from oahu_solar import config as C  # noqa: E402
from oahu_solar.ingest import run_ingest  # noqa: E402
from oahu_solar.parcels import download_parcel_centroids  # noqa: E402


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--refresh", action="store_true", help="re-download the dataset (validated before replacing)")
    ap.add_argument("--skip-download", action="store_true", help="never download; use the local CSV")
    ap.add_argument("--csv", type=Path, help="path to an already-downloaded CSV")
    ap.add_argument("--no-parcels", action="store_true", help="do not download parcel centroids if missing")
    ap.add_argument("--no-count-check", action="store_true", help="skip comparing row count to the live API")
    a = ap.parse_args()

    if not C.PARCEL_CSV.exists() and not a.no_parcels and not a.skip_download:
        try:
            download_parcel_centroids()
        except Exception as e:  # noqa: BLE001
            print(f"WARNING: parcel centroid download failed ({e}); map coordinates will be pending.")

    summary = run_ingest(refresh=a.refresh, skip_download=a.skip_download, csv_path=a.csv,
                         check_official_count=not a.no_count_check)
    print("\n=== Ingestion summary ===")
    keys = ["total_records", "pv_install_permits", "battery_install_permits", "combined_pv_battery_permits",
            "pv_removal_permits", "battery_removal_permits", "battery_excluded_mentions",
            "solar_thermal_or_non_pv_solar", "unclassifiable_records", "unlinkable_permits",
            "missing_address", "missing_description", "properties", "parcel_centroids",
            "coverage_created_min", "coverage_created_max", "earliest_pv_permit", "latest_pv_permit"]
    for k in keys:
        print(f"  {k:32s} {summary[k]}")
    print("  property classifications:")
    for k, v in sorted(summary["property_classifications"].items(), key=lambda kv: -kv[1]):
        print(f"     {v:>8,}  {k}")
    print("  property coordinates:", json.dumps(summary["property_geo_status"]))
    print(f"\nDatabase: {C.PERMITS_DB}")


if __name__ == "__main__":
    main()
