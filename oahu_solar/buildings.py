"""Put map dots on the house instead of the middle of the lot.

Parcel centroids can sit in a yard, on a driveway or on the neighbor's side of a flag lot. The City publishes the
center point of every building on Oahu, tagged with its TMK (and sometimes its street address), plus building
footprints with their floor area. Joined together, that gives "the buildings on this lot and how big each is".

A home's dot goes on:
  1. the building whose City address has the home's house number, if there is one;
  2. otherwise the largest building on the lot (the house, not the garage or shed);
  3. lots holding several houses with no address to tell them apart keep the lot center: guessing would put
     two homes on the same roof.
Homes on lots with no buildings in the City data keep the lot center too.

The download (about 240 requests to the City's ArcGIS open-data service, once) lives in its own database file,
so rebuilding the permit database never touches it, and it never touches user tracking data.

    python -m oahu_solar.buildings            # download / refresh
"""
from __future__ import annotations

import json
import math
import re
import sqlite3
import time
import urllib.parse
import urllib.request
from collections import defaultdict
from pathlib import Path

from . import config as C
from .normalize import normalize_house

POINTS_URL = ("https://services.arcgis.com/tNJpAOha4mODLkXz/arcgis/rest/services/"
              "Building_Footprint_Centerpoints/FeatureServer/4/query")
FOOTPRINTS_URL = ("https://services.arcgis.com/tNJpAOha4mODLkXz/arcgis/rest/services/"
                  "Footprints_Zoning2/FeatureServer/0/query")
PAGE = 2000
MATCH_DEG = 0.00006  # ~6 m: a building's center point and its footprint centroid are the same spot (seen ~1.5 m)
_HOUSE_RE = re.compile(r"^\s*(\d{1,3}-\d{1,5}[A-Z]?|\d{1,6}[A-Z]?)\b")


def db_path() -> Path:
    return C.DATA_DIR / "buildings.db"


def _query(url: str, params: dict) -> dict:
    q = urllib.parse.urlencode({**params, "f": "json"})
    for attempt in range(5):
        try:
            req = urllib.request.Request(f"{url}?{q}", headers={"User-Agent": "oahu-solar-lookup/1.0"})
            with urllib.request.urlopen(req, timeout=90) as r:
                d = json.load(r)
            if "error" in d:
                raise RuntimeError(d["error"])
            return d
        except Exception:
            if attempt == 4:
                raise
            time.sleep(2 ** attempt)
    raise AssertionError


def _pages(url: str, params: dict, label: str, progress):
    offset = 0
    while True:
        d = _query(url, {**params, "orderByFields": "objectid" if "Centerpoints" in url else "OBJECTID_1",
                         "resultOffset": offset, "resultRecordCount": PAGE, "outSR": 4326})
        feats = d.get("features", [])
        yield from feats
        offset += len(feats)
        progress(f"{label}: {offset:,}")
        if not feats or not d.get("exceededTransferLimit"):
            break
        time.sleep(0.2)  # be gentle


def house_number(addr: str | None) -> str:
    m = _HOUSE_RE.match(addr or "")
    return normalize_house(m.group(1)) if m else ""


def download(progress=print) -> int:
    """Fetch building points + footprint areas, join them, store per building: tmk, house number, lat, lon, area."""
    pts = [(f["attributes"].get("tmk") or "", f["attributes"].get("structureaddress"),
            f["geometry"]["y"], f["geometry"]["x"])
           for f in _pages(POINTS_URL, {"where": "1=1", "outFields": "tmk,structureaddress"}, "building points",
                           progress)
           if f.get("geometry")]
    grid: dict[tuple[int, int], list[tuple[float, float, float]]] = defaultdict(list)
    cell = 0.0002
    for f in _pages(FOOTPRINTS_URL, {"where": "1=1", "outFields": "Shapearea", "returnGeometry": "false",
                                     "returnCentroid": "true"}, "footprints", progress):
        c = f.get("centroid")
        if c:
            grid[(int(c["y"] / cell), int(c["x"] / cell))].append((c["y"], c["x"], f["attributes"].get("Shapearea") or 0))

    def area_at(lat, lon):
        gy, gx = int(lat / cell), int(lon / cell)
        best, best_d = 0.0, MATCH_DEG
        for dy in (-1, 0, 1):
            for dx in (-1, 0, 1):
                for y, x, a in grid.get((gy + dy, gx + dx), ()):
                    d = math.hypot(y - lat, (x - lon) * 0.93)
                    if d < best_d:
                        best, best_d = a, d
        return best

    rows = [(tmk, house_number(addr), lat, lon, area_at(lat, lon)) for tmk, addr, lat, lon in pts if tmk]
    path = db_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.unlink(missing_ok=True)
    con = sqlite3.connect(tmp)
    con.execute("CREATE TABLE buildings (tmk TEXT, house TEXT, lat REAL, lon REAL, area REAL)")
    con.executemany("INSERT INTO buildings VALUES (?,?,?,?,?)", rows)
    con.execute("CREATE INDEX buildings_tmk ON buildings (tmk)")
    con.execute("CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT)")
    con.execute("INSERT INTO meta VALUES ('downloaded', datetime('now'))")
    con.commit()
    con.close()
    tmp.replace(path)  # swap in only a complete download
    progress(f"saved {len(rows):,} buildings to {path}")
    return len(rows)


def version() -> float:
    """Changes when the buildings are re-downloaded (for cache keys)."""
    p = db_path()
    return p.stat().st_mtime if p.exists() else 0.0


def load() -> dict[str, list[tuple[str, float, float, float]]]:
    """tmk -> [(house, lat, lon, area)], or {} when the buildings haven't been downloaded."""
    path = db_path()
    if not path.exists():
        return {}
    con = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    out: dict[str, list] = defaultdict(list)
    for tmk, house, lat, lon, area in con.execute("SELECT tmk, house, lat, lon, area FROM buildings"):
        out[tmk].append((house or "", lat, lon, area or 0.0))
    con.close()
    return dict(out)


def house_point(bldgs: list[tuple[str, float, float, float]], house: str, unit: str,
                homes_on_lot: int) -> tuple[float, float] | None:
    """Where to draw one home, from the buildings on its lot; None = keep the lot center."""
    if not bldgs:
        return None
    h = normalize_house(house or "")
    same = [b for b in bldgs if b[0] and b[0] == h]
    if same:
        b = max(same, key=lambda b: b[3])
        return b[1], b[2]
    if homes_on_lot > 1 and not unit:
        return None  # several houses on one lot, nothing says which building is this one
    b = max(bldgs, key=lambda b: b[3])
    return b[1], b[2]


if __name__ == "__main__":
    download()
