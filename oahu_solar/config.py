"""Central configuration: paths, source URLs, and user-facing wording."""
from __future__ import annotations

import os
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = Path(os.environ.get("OAHU_SOLAR_DATA_DIR", PROJECT_ROOT / "data"))
RAW_DIR = DATA_DIR / "raw"
PARCEL_DIR = DATA_DIR / "parcels"
BACKUP_DIR = DATA_DIR / "backups"

PERMITS_DB = Path(os.environ.get("OAHU_SOLAR_PERMITS_DB", DATA_DIR / "permits.db"))
TRACKER_DB = Path(os.environ.get("OAHU_SOLAR_TRACKER_DB", DATA_DIR / "tracker.db"))

RAW_CSV = RAW_DIR / "honolulu_building_permits_4vab-c87q.csv"
PARCEL_CSV = PARCEL_DIR / "oahu_parcel_centroids.csv"

# ---- Source: City & County of Honolulu building permits (Socrata) ----
DATASET_ID = "4vab-c87q"
DATASET_NAME = "Building Permits - January 1, 2005 through June 30, 2025"
DATASET_LANDING = "https://data.honolulu.gov/d/4vab-c87q"
DATASET_CSV_URL = "https://data.honolulu.gov/api/v3/views/4vab-c87q/export.csv?accessType=DOWNLOAD"
# Alternative official endpoints, used only if the primary export fails.
DATASET_CSV_URL_ALT = "https://data.honolulu.gov/api/views/4vab-c87q/rows.csv?accessType=DOWNLOAD"
DATASET_JSON_API = "https://data.honolulu.gov/resource/4vab-c87q.json"
DATASET_COLUMNS_URL = "https://data.honolulu.gov/api/views/4vab-c87q/columns.json"
DATASET_COUNT_URL = "https://data.honolulu.gov/resource/4vab-c87q.json?$select=count(*)%20as%20n"
COVERAGE_END_LABEL = "June 30, 2025"

# ---- Source: State of Hawaii GIS, Oahu parcels (TMK polygons) ----
PARCEL_LAYER_URL = "https://geodata.hawaii.gov/arcgis/rest/services/ParcelsZoning/MapServer/11"
PARCEL_SOURCE_LABEL = "Oahu parcel centroid (State of Hawaii Statewide GIS Program / C&C Honolulu)"

DPP_PROPERTY_SEARCH = "https://dppweb.honolulu.gov/DPPWeb/default.aspx?PossePresentation=PropertySearch"

APP_TITLE = "Oahu Solar Lookup"
DATA_NOTICE = (
    "Historical Honolulu permit records through June 30, 2025. Newer installations, "
    "unpermitted work, and equipment changes may not be reflected."
)

# Columns that must be present in a valid download (subset actually used).
REQUIRED_COLUMNS = [
    "objectid", "buildingpermitno", "externalfilenum", "externalid", "address", "joblocation",
    "jobaddress", "tmk", "proposeduse", "otherwork", "statusdescription", "statusid", "issuedate",
    "createddate", "completeddate", "solar", "solarvpinstallation", "contractor",
    "contractorelectrical", "commercialresidential", "structurecode", "occupancygroupassessed",
    "buildingpermittype", "electricalwork", "plumbingwork", "estimatedvalueofwork",
]
MIN_EXPECTED_ROWS = 400_000  # the snapshot holds 432,021 rows; guard against truncated downloads

CANVASS_STATUSES = [
    "Not visited", "No answer", "Not interested", "Interested", "Bill collected",
    "Appointment scheduled", "Follow-up needed", "Existing battery confirmed",
    "No solar confirmed", "Closed", "Do not contact",
]
MANUAL_EQUIPMENT_VALUES = ["Unknown", "Confirmed present", "Confirmed absent"]

# Overall property classifications (exact wording required by spec)
CLS_SOLAR_NO_BATTERY = "Solar recorded — no battery record found"
CLS_SOLAR_AND_BATTERY = "Solar and battery recorded"
CLS_BATTERY_NO_SOLAR = "Battery recorded — no solar record found"
CLS_NONE = "No solar or battery records found"
CLS_UNCERTAIN = "Uncertain — manual review required"
CLS_NOT_FOUND = "Address not found"
CLASSIFICATIONS = [CLS_SOLAR_NO_BATTERY, CLS_SOLAR_AND_BATTERY, CLS_BATTERY_NO_SOLAR,
                   CLS_NONE, CLS_UNCERTAIN, CLS_NOT_FOUND]

# Match confidence labels
MATCH_EXACT = "Exact match"
MATCH_NORMALIZED = "Normalized match"
MATCH_POSSIBLE = "Possible match"
MATCH_AMBIGUOUS = "Ambiguous match"
MATCH_NOT_FOUND = "Address not found"
MATCH_LABELS = [MATCH_EXACT, MATCH_NORMALIZED, MATCH_POSSIBLE, MATCH_AMBIGUOUS, MATCH_NOT_FOUND]
RELIABLE_MATCHES = {MATCH_EXACT, MATCH_NORMALIZED}

# Table colours (spec section 7) and marker colours (spec section 17)
CLASS_COLORS = {
    CLS_SOLAR_NO_BATTERY: "#2e7d32",   # green
    CLS_SOLAR_AND_BATTERY: "#1565c0",  # blue
    CLS_NONE: "#757575",               # gray
    CLS_UNCERTAIN: "#ef6c00",          # orange
    CLS_NOT_FOUND: "#c62828",          # red
    CLS_BATTERY_NO_SOLAR: "#6a1b9a",   # purple
}
CLASS_BG = {
    CLS_SOLAR_NO_BATTERY: "#e8f5e9",
    CLS_SOLAR_AND_BATTERY: "#e3f2fd",
    CLS_NONE: "#f2f2f2",
    CLS_UNCERTAIN: "#fff3e0",
    CLS_NOT_FOUND: "#ffebee",
    CLS_BATTERY_NO_SOLAR: "#f3e5f5",
}

# Geocoding statuses
GEO_VERIFIED = "Verified property coordinates"
GEO_APPROX = "Approximate coordinates"
GEO_AMBIGUOUS = "Ambiguous location"
GEO_PENDING = "Pending geocoding"
GEO_FAILED = "Geocoding failed"
GEO_STATUSES = [GEO_VERIFIED, GEO_APPROX, GEO_AMBIGUOUS, GEO_PENDING, GEO_FAILED]


# Installer names highlighted in Quick Check as "your" systems (matched against the permit contractor).
# Vivint Solar was acquired by Sunrun in 2020. Add the other brand you sold under here.
YOUR_BRANDS = ["SUNRUN", "VIVINT"]
