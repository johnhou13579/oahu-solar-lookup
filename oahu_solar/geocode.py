"""Optional, user-triggered fallback geocoding for properties without official parcel coordinates.

Primary coordinates come from official TMK parcel centroids (no network at search time).
This fallback uses OpenStreetMap Nominatim *only when the user clicks the button*, respects
its usage policy (max 1 request/second, small batches, identifying User-Agent, results
cached permanently in tracker.db) and never stores ZIP/city-centroid results.
"""
from __future__ import annotations

import json
import time
import urllib.parse
import urllib.request

from . import config as C
from . import tracker as T

NOMINATIM = "https://nominatim.openstreetmap.org/search"
UA = "OahuSolarLookup/0.1 (local single-user research tool)"
MAX_BATCH = 50
_ACCEPT_TYPES = {"house", "building", "residential", "apartments", "detached", "semidetached_house",
                 "terrace", "yes"}


def geocode_one(address: str) -> dict | None:
    q = urllib.parse.urlencode({"q": f"{address}, Oahu, Hawaii", "format": "jsonv2", "limit": 1,
                                "countrycodes": "us", "addressdetails": 1,
                                "viewbox": "-158.30,21.75,-157.62,21.24", "bounded": 1})
    req = urllib.request.Request(f"{NOMINATIM}?{q}", headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=30) as r:
        data = json.loads(r.read())
    if not data:
        return None
    hit = data[0]
    addr = hit.get("address", {})
    # Only accept results resolved to a house number — never a street, ZIP or city centroid.
    if not addr.get("house_number"):
        return {"status": C.GEO_FAILED, "reason": "result was not a specific house"}
    return {"lat": float(hit["lat"]), "lon": float(hit["lon"]), "status": C.GEO_APPROX,
            "confidence": "low", "source": f"OpenStreetMap Nominatim ({hit.get('display_name', '')[:80]})"}


def geocode_pending(con, uids: list[str], log=print) -> dict:
    stats = {"cached": 0, "geocoded": 0, "failed": 0, "skipped": 0}
    for i, uid in enumerate(uids[:MAX_BATCH]):
        p = T.get_property(con, uid)
        if not p or p["coord_manual"] or p["lat"] is not None:
            stats["skipped"] += 1
            continue
        key = "nominatim:" + (p["display_address"] or p["input_address"]).upper()
        c = T.cached_geocode(con, key)
        if c:
            stats["cached"] += 1
            if c["lat"] is not None:
                T.set_coordinates(con, uid, c["lat"], c["lon"], c["source"], c["status"], c["confidence"], key)
            continue
        try:
            time.sleep(1.1)  # Nominatim policy: <= 1 request / second
            res = geocode_one(p["display_address"] or p["input_address"])
        except Exception as e:  # noqa: BLE001
            log(f"geocoding error for {uid}: {e}")
            stats["failed"] += 1
            continue
        if res and res.get("lat") is not None:
            T.set_coordinates(con, uid, res["lat"], res["lon"], res["source"], res["status"], res["confidence"], key)
            stats["geocoded"] += 1
        else:
            T.set_coordinates(con, uid, None, None, "OpenStreetMap Nominatim: no house-level result",
                              C.GEO_FAILED, "", key)
            stats["failed"] += 1
    return stats
