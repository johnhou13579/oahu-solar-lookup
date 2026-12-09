"""Official Oahu parcel (TMK) centroids from the State of Hawaii Statewide GIS Program.

One-time bulk download (≈172k parcels, ~175 paged requests) of the public ArcGIS
"Oahu Parcels" layer.  Geometry is simplified server-side and only a centroid per TMK is
kept locally, so no external geocoder is needed for permit-matched properties.
"""
from __future__ import annotations

import csv
import json
import math
import time
import urllib.parse
import urllib.request
from pathlib import Path

from . import config as C

UA = "OahuSolarLookup/0.1 (local research tool)"


def _ring_centroid(ring):
    a = cx = cy = 0.0
    n = len(ring)
    for i in range(n - 1):
        x0, y0 = ring[i][:2]
        x1, y1 = ring[i + 1][:2]
        cr = x0 * y1 - x1 * y0
        a += cr
        cx += (x0 + x1) * cr
        cy += (y0 + y1) * cr
    if abs(a) < 1e-14:
        xs = [p[0] for p in ring]
        ys = [p[1] for p in ring]
        return sum(xs) / len(xs), sum(ys) / len(ys), 0.0
    a *= 0.5
    return cx / (6 * a), cy / (6 * a), a


def polygon_centroid(rings):
    """Area-weighted centroid of an Esri polygon (outer rings clockwise, holes counter-clockwise)."""
    tot = sx = sy = 0.0
    for r in rings:
        if len(r) < 3:
            continue
        x, y, a = _ring_centroid(r)
        tot += a
        sx += x * a
        sy += y * a
    if abs(tot) < 1e-14:
        pts = [p for r in rings for p in r]
        if not pts:
            return None
        return sum(p[0] for p in pts) / len(pts), sum(p[1] for p in pts) / len(pts)
    return sx / tot, sy / tot


def _get(url, params, retries=4):
    q = url + "?" + urllib.parse.urlencode(params)
    for i in range(retries):
        try:
            req = urllib.request.Request(q, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=120) as r:
                return json.loads(r.read().decode("utf-8"))
        except Exception:  # noqa: BLE001
            if i == retries - 1:
                raise
            time.sleep(2 * (i + 1))


def download_parcel_centroids(out_path: Path = C.PARCEL_CSV, page_size: int = 1000, log=print) -> int:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    base = C.PARCEL_LAYER_URL + "/query"
    total = _get(base, {"where": "1=1", "returnCountOnly": "true", "f": "json"})["count"]
    log(f"Oahu parcels reported by server: {total}")
    tmp = out_path.with_suffix(".partial")
    n = 0
    with tmp.open("w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["tmk", "lat", "lon", "gisacres"])
        offset = 0
        while offset < total:
            d = _get(base, {
                "where": "1=1", "outFields": "tmk,tmk8num,gisacres", "returnGeometry": "true",
                "outSR": "4326", "geometryPrecision": "6", "maxAllowableOffset": "0.00003",
                "orderByFields": "objectid", "resultOffset": offset, "resultRecordCount": page_size,
                "f": "json"})
            feats = d.get("features", [])
            if not feats:
                break
            for f in feats:
                a = f.get("attributes", {})
                tmk = str(a.get("tmk8num") or a.get("tmk") or "").strip()
                g = f.get("geometry") or {}
                c = polygon_centroid(g.get("rings") or [])
                if not tmk or not c or not all(map(math.isfinite, c)):
                    continue
                lon, lat = c
                if not (21.2 < lat < 21.8 and -158.4 < lon < -157.6):
                    continue  # outside Oahu bounding box -> discard rather than guess
                w.writerow([tmk.zfill(8), f"{lat:.6f}", f"{lon:.6f}", a.get("gisacres") or ""])
                n += 1
            offset += len(feats)
            if (offset // page_size) % 20 == 0:
                log(f"  {offset}/{total} parcels fetched")
    tmp.replace(out_path)
    log(f"Saved {n} parcel centroids -> {out_path}")
    return n
