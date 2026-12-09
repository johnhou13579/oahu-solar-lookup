"""permits.db — government permit records, classifications and property index (read-only at runtime)."""
from __future__ import annotations

import sqlite3
from pathlib import Path

from . import config as C

SCHEMA = """
PRAGMA journal_mode = OFF;
PRAGMA synchronous = OFF;

CREATE TABLE ingest_meta (key TEXT PRIMARY KEY, value TEXT);

-- Raw permit records (relevant source fields preserved verbatim; contractor phone/address dropped)
CREATE TABLE permits (
    objectid INTEGER PRIMARY KEY,
    source_id TEXT NOT NULL,
    permit_no TEXT, app_no TEXT, external_id TEXT,
    address_raw TEXT, joblocation_raw TEXT, jobaddress_raw TEXT,
    tmk_raw TEXT, tmks TEXT,
    proposeduse TEXT, otherwork TEXT, permit_type TEXT, structurecode TEXT, occupancy TEXT,
    commercialresidential TEXT, statusdescription TEXT, statusid TEXT, status_category TEXT,
    issuedate TEXT, createddate TEXT, completeddate TEXT, permit_date TEXT,
    solar_flag TEXT, pv_flag TEXT, electricalwork TEXT, plumbingwork TEXT, estimated_value REAL,
    contractor_name TEXT, contractor_electrical TEXT
);

-- Classification per permit, with evidence
CREATE TABLE permit_class (
    objectid INTEGER PRIMARY KEY REFERENCES permits(objectid),
    pv_install INTEGER, pv_removal INTEGER, pv_reinstall INTEGER, pv_expansion INTEGER,
    battery_install INTEGER, battery_removal INTEGER, battery_excluded INTEGER, solar_thermal INTEGER,
    rules TEXT, keywords TEXT, reason TEXT
);

-- Normalized properties (one per normalized address incl. unit) with precomputed summary
CREATE TABLE properties (
    property_key TEXT PRIMARY KEY,           -- HOUSE|STREET|UNIT (stable across refreshes)
    house TEXT, street TEXT, unit TEXT, base_key TEXT,
    display_address TEXT, zip TEXT, city TEXT, tmks TEXT,
    n_permits INTEGER, n_solar_permits INTEGER, n_battery_permits INTEGER,
    solar_status TEXT, battery_status TEXT, classification TEXT,
    first_solar_date TEXT, latest_solar_date TEXT, first_battery_date TEXT, latest_battery_date TEXT,
    solar_contractor TEXT, solar_permit_status TEXT, battery_permit_status TEXT,
    has_pv_removal INTEGER, has_battery_removal INTEGER, has_pv_expansion INTEGER,
    combined_install INTEGER, review_flags TEXT,
    lat REAL, lon REAL, geo_status TEXT, geo_confidence TEXT, geo_source TEXT, geo_tmk TEXT
);

CREATE TABLE property_permits (
    property_key TEXT NOT NULL, objectid INTEGER NOT NULL,
    link_source TEXT,          -- address / joblocation / jobaddress (comma-joined)
    tmk_check TEXT,            -- consistent / inconsistent / unknown
    shared_link INTEGER DEFAULT 0, -- permit also linked to a different property
    PRIMARY KEY (property_key, objectid)
);

-- Exact textual forms seen in the source + rejected (TMK-inconsistent) alternate addresses
CREATE TABLE address_aliases (
    alias TEXT NOT NULL, property_key TEXT NOT NULL, kind TEXT NOT NULL,
    PRIMARY KEY (alias, property_key, kind)
);

CREATE TABLE property_tmks (property_key TEXT NOT NULL, tmk TEXT NOT NULL, PRIMARY KEY (property_key, tmk));
CREATE TABLE parcel_centroids (tmk TEXT PRIMARY KEY, lat REAL, lon REAL, gisacres REAL);
"""

INDEXES = """
CREATE INDEX ix_permits_permit_no ON permits(permit_no);
CREATE INDEX ix_permits_app_no ON permits(app_no);
CREATE INDEX ix_permits_date ON permits(permit_date);
CREATE INDEX ix_permits_status ON permits(status_category);
CREATE INDEX ix_class_pv ON permit_class(pv_install);
CREATE INDEX ix_class_bat ON permit_class(battery_install);
CREATE INDEX ix_prop_base ON properties(base_key);
CREATE INDEX ix_prop_house_street ON properties(house, street);
CREATE INDEX ix_prop_house ON properties(house);
CREATE INDEX ix_prop_class ON properties(classification);
CREATE INDEX ix_prop_solar ON properties(solar_status);
CREATE INDEX ix_prop_battery ON properties(battery_status);
CREATE INDEX ix_prop_first_solar ON properties(first_solar_date);
CREATE INDEX ix_pp_objectid ON property_permits(objectid);
CREATE INDEX ix_alias_prop ON address_aliases(property_key);
CREATE INDEX ix_tmk_tmk ON property_tmks(tmk);
"""


def connect(path: Path | str = None, readonly: bool = True) -> sqlite3.Connection:
    path = Path(path or C.PERMITS_DB)
    if readonly:
        if not path.exists():
            raise FileNotFoundError(
                f"{path} not found. Run `python scripts/ingest.py` to download and import the permit data.")
        con = sqlite3.connect(f"file:{path}?mode=ro", uri=True, check_same_thread=False)
    else:
        con = sqlite3.connect(path, check_same_thread=False)
    con.row_factory = sqlite3.Row
    return con


def get_meta(con: sqlite3.Connection) -> dict:
    return {r["key"]: r["value"] for r in con.execute("SELECT key, value FROM ingest_meta")}
