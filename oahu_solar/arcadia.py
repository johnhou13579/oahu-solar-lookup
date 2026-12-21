"""Arcadia, CA: every home with a residential solar permit since mid-2018, and whether a battery permit is on record.

Source: the City of Arcadia's monthly "Permit Listing Report" PDFs (Building Services → Permit Activity Reports),
published for anyone to download. Each issued permit lists its address, contractor, description and APN.
Homes are placed with LA County's public parcel map (by APN) and, where one building clearly sits on the lot,
on that building (LARIAC 2020 building outlines). Owner names in the reports are not kept.

Build (a few minutes, gentle on both sites):   python -m oahu_solar.arcadia
Writes data/arcadia.db; scripts/pack_data.sh copies it into deploy/data for the hosted app.
"""
from __future__ import annotations

import json
import re
import sqlite3
import time
import urllib.parse
import urllib.request
from collections import defaultdict
from datetime import datetime
from pathlib import Path

from . import config as C
from .dpp import BATTERY_RE

LIST_URL = "https://www.arcadiaca.gov/government/development_services/building_services/permit_activity_report.php"
DOC_BASE = "https://www.arcadiaca.gov/Document%20Center/Government/Development%20Services/Building%20Services/"
PARCELS = "https://public.gis.lacounty.gov/public/rest/services/LACounty_Cache/LACounty_Parcel/MapServer/0/query"
BUILDINGS = ("https://public.gis.lacounty.gov/public/rest/services/LACounty_Dynamic/LARIAC_Buildings_2020/"
             "MapServer/0/query")
UA = "Mozilla/5.0 (OahuSolarLookup; Arcadia permit map)"
WORK = C.DATA_DIR / "arcadia"
DB = C.DATA_DIR / "arcadia.db"
SHIPPED = Path(__file__).resolve().parent.parent / "deploy" / "data" / "arcadia.sqlite"  # *.db is gitignored

SOLAR_SECTIONS = ("Solar- Residential", "SolarApp")          # new solar systems (incl. "Over 10 KW", SolarAPP+)
OTHER_SECTIONS = ("Electrical Residential", "Elec-", "Reroof", "Res-", "MEP - Residential")
PV = re.compile(r"\b(SOLAR|PHOTO\s?VOLTAIC|PV\d?|MODULES?|SOLAR\s+PANELS?)\b", re.I)
EXISTING_PV = re.compile(r"(R\s?&\s?R|REMOVE|RE-?INSTALL|DETACH|UNDER|EXISTING|EXIST\.)[^.]{0,40}(SOLAR|PV)|"
                         r"(SOLAR|PV)[^.]{0,30}(R\s?&\s?R|REMOVE|RE-?INSTALL|DETACH)", re.I)
DESC_START = re.compile(r"\b(INSTALL\w*|ROOF\w*|RE-?ROOF\w*|SOLAR|PV\d*|PHOTOVOLTAIC|MODULES?|PANELS?|BATTER\w*|ESS|"
                        r"POWERWALL|ENERGY STORAGE|MICRO\w*|INVERTERS?|\(?\d+(?:\.\d+)?\s*KW\w*)\b", re.I)
KW = re.compile(r"(\d+(?:\.\d+)?)\s*KW\s*(?:DC)?\b", re.I)
REC = re.compile(r"^(\d{2}/\d{2}/\d{4}) ([A-Z][A-Za-z+]*-\d{2}-\d{3,5})\s*(.*)$")

# installers, matched anywhere in a permit (most specific first); Tesla only by company name, never "Powerwall"
INSTALLERS = [
    ("SUNRUN", "Sunrun"), ("VIVINT", "Vivint"), ("TESLA ENERGY|TESLA,? INC|SOLARCITY", "Tesla"),
    ("SUNPOWER", "SunPower"), ("TRUE POWER SOLAR|SUN BEES", "True Power Solar"), ("SOLAR OPTIMUM", "Solar Optimum"),
    ("FREEDOM FOREVER", "Freedom Forever"), ("SOLARMAX", "SolarMax"), ("SOLAR VAST", "Solar Vast Energy"),
    ("AXIA SOLAR", "Axia Solar"), ("NEXUS ENERGY", "Nexus Energy Systems"), ("LENNAR", "Lennar (new home)"),
    ("GREEN CONVERGENCE", "Green Convergence"), ("SEMPER SOLARIS", "Semper Solaris"), ("SUNCO\\b", "Sunco"),
    ("INFINITY SOLAR", "Infinity Solar"), ("BRIGHT SPOT", "Bright Spot Solar"), ("FORME SOLAR", "Forme Solar"),
    ("ALTADENA ENERGY", "Altadena Energy & Solar"), ("LA SOLAR GROUP", "LA Solar Group"), ("HPM SOLAR", "HPM Solar"),
    ("SUNNOVA", "Sunnova"), ("SOLAR TECH ENERGY", "Solar Tech Energy"), ("GREENSPIRE", "Greenspire"),
    ("J ?D ?C ENERGY", "JDC Energy"), ("FUTURE ENERGY", "Future Energy"),
]
BRAND = [(re.compile(p, re.I), n) for p, n in INSTALLERS]


def _get(url: str, timeout: int = 60) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


# --- 1. the monthly reports ------------------------------------------------------------------------------------
def download_reports() -> int:
    """Fetch report PDFs not downloaded yet (one at a time). Returns how many were new."""
    pdf_dir = WORK / "pdf"
    pdf_dir.mkdir(parents=True, exist_ok=True)
    page = _get(LIST_URL).decode("utf-8", "replace")
    paths = sorted(set(re.findall(r"Permit Activity Report/\d{4}/[^\"]*?\.pdf", page)))
    new = 0
    for p in paths:
        year = p.split("/")[1]
        f = pdf_dir / f"{year}-{Path(p).name.replace(' ', '_')}"
        if f.exists() and f.stat().st_size:
            continue
        f.write_bytes(_get(DOC_BASE + urllib.parse.quote(p)))
        new += 1
        time.sleep(1)
    return new


def _text(pdf: Path) -> str:
    txt = WORK / "txt" / (pdf.stem + ".txt")
    if not txt.exists():
        import pypdf  # only needed to build
        txt.parent.mkdir(parents=True, exist_ok=True)
        txt.write_text("\n".join((p.extract_text() or "") for p in pypdf.PdfReader(pdf).pages))
    return txt.read_text()


def parse_report(text: str) -> list[dict]:
    """Permits in one report: date, permit, address, section, apn, lines (everything between)."""
    recs, cur, pending = [], None, []
    for line in text.splitlines():
        m = REC.match(line)
        if m:
            cur = {"date": m[1], "permit": m[2], "head": m[3].strip(), "lines": [], "apn": ""}
            recs.append(cur)
            pending.append(cur)
            continue
        t = re.match(r"^Totals for (.+?)Record\(s\)", line)
        if t:
            for r in pending:
                r["section"] = t[1].strip()
            pending, cur = [], None
            continue
        if cur is not None:
            if line.startswith("APN #"):
                cur["apn"] = re.sub(r"\D", "", line)
                cur = None
            else:
                cur["lines"].append(line.rstrip())
    for r in recs:
        r.setdefault("section", "")
        # the street address can wrap onto the next line ("280 W ORANGE GROVE" / "AVE") before "Arcadia, CA"
        addr, rest = r["head"], r["lines"]
        for i, l in enumerate(rest):
            if l.startswith("Arcadia"):
                addr = " ".join([addr] + [x.strip() for x in rest[:i]])
                r["lines"] = rest[i + 1:]
                break
        r["address"] = re.sub(r"\s+", " ", addr).strip().upper()
    return recs


def installer(r: dict) -> str:
    text = " ".join(r["lines"])
    for rx, name in BRAND:
        if rx.search(text):
            return name
    # otherwise the licensed contractor, which the report marks with "*"
    for i, l in enumerate(r["lines"]):
        if l.endswith("*"):
            name = l
            j = i - 1
            while (j >= 0 and r["lines"][j].isupper() and not re.search(r"\d", r["lines"][j])
                   and len(r["lines"][j]) < 40):
                name = r["lines"][j] + " " + name
                j -= 1
            name = re.sub(r"^(?:(?:AVE|DR|ST|RD|BLVD|LN|WAY|PL|CT|ARCADIA,? CA)\s+)+", "", name.strip(" *"))
            return re.sub(r"\s+", " ", name).strip().title()
    return ""


def description(r: dict) -> str:
    """The work description, with the owner/contractor lines before it left out."""
    lines = r["lines"]
    star = max((i for i, l in enumerate(lines) if l.endswith("*")), default=-1)
    text = " ".join(l for l in lines[star + 1:] if not l.startswith("$"))
    text = re.sub(r"\$[\d,]+\.\d\d.*$", "", text)
    if star < 0:
        m = DESC_START.search(text)
        text = text[m.start():] if m else ""
    return re.sub(r"\s+", " ", text).strip(" .;,")[:220]


def kind(r: dict) -> str | None:
    """'solar' (new system), 'battery', 'solar_seen' (another permit shows solar already there) or None."""
    if "Commercial" in r["section"]:
        return None
    text = " ".join(r["lines"])
    battery = bool(BATTERY_RE.search(text))
    if r["section"].startswith(SOLAR_SECTIONS):
        return "solar+battery" if battery else "solar"
    if not r["section"].startswith(OTHER_SECTIONS):
        return None
    if battery:
        return "battery"
    if EXISTING_PV.search(text) or (r["section"].startswith(("Electrical", "Elec-")) and PV.search(text)):
        return "solar_seen"
    return None


OWNER_ADDR = re.compile(r"^\d+[A-Z]?(?:-\d+)?\s+(?:[NSEW]\s+)?[A-Z0-9][A-Z0-9 .#'/-]*$")


def owner(r: dict) -> str | None:
    """The owner's name, when the permit lists it: name line(s), then their street address, before the contractor."""
    lines = r["lines"]
    star = next((i for i, l in enumerate(lines) if l.endswith("*")), len(lines))
    for i in range(1, min(4, star)):
        if OWNER_ADDR.match(lines[i]) and not re.search(r"\b(AMP|KW|PANEL|SQ|FT)\b", lines[i]):
            name = " ".join(x.strip() for x in lines[:i])
            return name if not re.search(r"[\d*$:]", name) and 3 <= len(name) <= 70 else None
    return None


def owners() -> dict[str, tuple[str, str, str]]:
    """{apn: (date, name, permit)}: the latest owner named on any of the lot's permits."""
    out = {}
    for pdf in sorted((WORK / "pdf").glob("*.pdf")):
        for r in parse_report(_text(pdf)):
            name = owner(r)
            if name and r["apn"]:
                d = datetime.strptime(r["date"], "%m/%d/%Y").date().isoformat()
                if r["apn"] not in out or d >= out[r["apn"]][0]:
                    out[r["apn"]] = (d, name, r["permit"])
    return out


def permits() -> list[dict]:
    out = []
    for pdf in sorted((WORK / "pdf").glob("*.pdf")):
        for r in parse_report(_text(pdf)):
            k = kind(r)
            if not k:
                continue
            d = datetime.strptime(r["date"], "%m/%d/%Y").date().isoformat()
            out.append({"date": d, "permit": r["permit"], "section": r["section"], "apn": r["apn"],
                        "address": r["address"], "kind": k, "installer": installer(r), "desc": description(r)})
    seen, uniq = set(), []
    for p in sorted(out, key=lambda p: p["date"]):  # a permit can appear in two monthly files
        if p["permit"] not in seen:
            seen.add(p["permit"])
            uniq.append(p)
    return uniq


# --- 2. where the homes are ------------------------------------------------------------------------------------
def _query(url: str, params: dict) -> dict:
    body = urllib.parse.urlencode({**params, "f": "json"}).encode()
    for attempt in range(5):  # the county's map servers drop the odd connection: wait and try again
        try:
            req = urllib.request.Request(url, data=body, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=90) as r:
                d = json.loads(r.read())
            if "error" in d:
                raise RuntimeError(d["error"])
            return d
        except Exception:
            if attempt == 4:
                raise
            time.sleep(5 * (attempt + 1))


def _cached(name: str, make):
    """Keep a step's result in data/arcadia/ so a re-run doesn't ask the county again."""
    f = WORK / f"{name}.json"
    if f.exists():
        return json.loads(f.read_text())
    v = make()
    f.write_text(json.dumps(v))
    return v


def _centroid(ring: list) -> tuple[float, float]:
    a = cx = cy = 0.0
    for (x1, y1), (x2, y2) in zip(ring, ring[1:] + ring[:1]):
        f = x1 * y2 - x2 * y1
        a += f
        cx += (x1 + x2) * f
        cy += (y1 + y2) * f
    if abs(a) < 1e-12:
        return sum(p[0] for p in ring) / len(ring), sum(p[1] for p in ring) / len(ring)
    return cx / (3 * a), cy / (3 * a)


def _area(ring: list) -> float:
    return abs(sum(x1 * y2 - x2 * y1 for (x1, y1), (x2, y2) in zip(ring, ring[1:] + ring[:1]))) / 2


def _inside(x: float, y: float, ring: list) -> bool:
    hit = False
    for (x1, y1), (x2, y2) in zip(ring, ring[1:] + ring[:1]):
        if (y1 > y) != (y2 > y) and x < (x2 - x1) * (y - y1) / (y2 - y1) + x1:
            hit = not hit
    return hit


def parcels(apns: list[str]) -> dict[str, dict]:
    """{apn: {"address", "ring" (lon/lat), "use"}} from LA County's parcel map, 100 at a time."""
    out = {}
    for i in range(0, len(apns), 100):
        part = apns[i:i + 100]
        d = _query(PARCELS, {"where": "AIN IN (" + ",".join(f"'{a}'" for a in part) + ")",
                             "outFields": "AIN,SitusFullAddress,UseType", "returnGeometry": "true", "outSR": 4326})
        for f in d.get("features", []):
            a = f["attributes"]
            rings = (f.get("geometry") or {}).get("rings") or []
            if rings:
                out[a["AIN"]] = {"address": (a.get("SitusFullAddress") or "").strip(), "use": a.get("UseType") or "",
                                 "ring": max(rings, key=_area)}
        time.sleep(0.5)
    return out


def buildings(lots: dict[str, dict]) -> dict[str, tuple[float, float]]:
    """{apn: (lon, lat)} of the biggest building on each lot (LARIAC 2020), in ~500 m tiles."""
    tiles = defaultdict(list)
    for apn, p in lots.items():
        x, y = _centroid(p["ring"])
        tiles[(int(x // 0.005), int(y // 0.005))].append(apn)
    out = {}
    for (tx, ty), members in tiles.items():
        rings = [lots[a]["ring"] for a in members]
        xs = [pt[0] for r in rings for pt in r]
        ys = [pt[1] for r in rings for pt in r]
        env = {"xmin": min(xs), "ymin": min(ys), "xmax": max(xs), "ymax": max(ys), "spatialReference": {"wkid": 4326}}
        blds, offset = [], 0
        while True:
            d = _query(BUILDINGS, {"geometry": json.dumps(env), "geometryType": "esriGeometryEnvelope",
                                   "inSR": 4326, "spatialRel": "esriSpatialRelIntersects", "outFields": "OBJECTID",
                                   "returnGeometry": "true", "outSR": 4326, "resultOffset": offset,
                                   "resultRecordCount": 1000})
            feats = d.get("features", [])
            for f in feats:
                rs = (f.get("geometry") or {}).get("rings") or []
                if rs:
                    r = max(rs, key=_area)
                    blds.append((_centroid(r), _area(r)))
            if len(feats) < 1000 or not d.get("exceededTransferLimit", len(feats) == 1000):
                break
            offset += 1000
        time.sleep(0.5)
        for a in members:
            on = [(c, ar) for c, ar in blds if _inside(c[0], c[1], lots[a]["ring"])]
            if on:
                out[a] = max(on, key=lambda b: b[1])[0]
    return out


CENSUS = "https://geocoding.geo.census.gov/geocoder/locations/addressbatch"


def census(addresses: dict[str, str], city: str = "Arcadia") -> dict[str, tuple[float, float]]:
    """{id: (lon, lat)} from the US Census batch geocoder (made for bulk use) for homes the parcel map couldn't
    place. These sit on the street at about the right house number: shown as approximate."""
    if not addresses:
        return {}
    import csv
    import io
    import uuid
    buf = io.StringIO()
    w = csv.writer(buf)
    for k, a in addresses.items():
        w.writerow([k, re.sub(r"\s+[A-Z]$", "", a), city, "CA", ""])  # drop a trailing unit letter
    b = uuid.uuid4().hex
    body = (f"--{b}\r\nContent-Disposition: form-data; name=\"benchmark\"\r\n\r\nPublic_AR_Current\r\n"
            f"--{b}\r\nContent-Disposition: form-data; name=\"addressFile\"; filename=\"a.csv\"\r\n"
            f"Content-Type: text/csv\r\n\r\n{buf.getvalue()}\r\n--{b}--\r\n").encode()
    req = urllib.request.Request(CENSUS, data=body, headers={"User-Agent": UA,
                                                             "Content-Type": f"multipart/form-data; boundary={b}"})
    with urllib.request.urlopen(req, timeout=300) as r:
        text = r.read().decode("utf-8", "replace")
    out = {}
    for row in csv.reader(io.StringIO(text)):
        if len(row) >= 6 and row[2] == "Match" and "," in row[5]:
            x, y = row[5].split(",")
            out[row[0]] = (float(x), float(y))
    return out


# --- 3. one row per home ---------------------------------------------------------------------------------------
SCHEMA = """
CREATE TABLE homes (key TEXT PRIMARY KEY, apn TEXT, address TEXT, street TEXT, lat REAL, lon REAL, spot TEXT,
    solar_year TEXT, installer TEXT, installers TEXT, has_battery INTEGER, battery_date TEXT, kw REAL,
    solar_source TEXT, permits TEXT, owner TEXT, owner_date TEXT);
CREATE TABLE meta (k TEXT PRIMARY KEY, v TEXT);
"""


def _street(addr: str) -> str:
    return re.sub(r"^\d+[A-Z]?\s+", "", addr).strip()


def build(fetch: bool = True) -> dict:
    if fetch:
        download_reports()
    ps = permits()
    by = defaultdict(list)
    for p in ps:
        by[p["apn"] or "addr:" + p["address"]].append(p)
    # only homes with solar on record
    by = {k: v for k, v in by.items() if any(p["kind"] in ("solar", "solar+battery", "solar_seen") for p in v)}
    apns = sorted(k for k in by if not k.startswith("addr:"))
    lots = _cached("parcels", lambda: parcels(apns))
    missing = [a for a in apns if a not in lots]
    if missing:  # new homes since the last build
        lots.update(parcels(missing))
        (WORK / "parcels.json").write_text(json.dumps(lots))
    houses = {a: tuple(v) for a, v in _cached("buildings", lambda: buildings(lots)).items()}
    unplaced = {k: (v[0]["address"]) for k, v in by.items() if k not in lots}
    street = {k: tuple(p) for k, p in _cached("census", lambda: census(unplaced)).items()}
    named = owners()
    rows = []
    for key, v in by.items():
        lot = lots.get(key)
        if lot and lot["use"] and lot["use"] != "Residential":
            continue
        new = [p for p in v if p["kind"] in ("solar", "solar+battery")]
        bat = [p for p in v if p["kind"] in ("battery", "solar+battery")]
        if key in houses:
            (lon, lat), spot = houses[key], "house"
        elif lot:
            (lon, lat), spot = _centroid(lot["ring"]), "lot"
        elif key in street:
            (lon, lat), spot = street[key], "street"
        else:
            lat = lon = None
            spot = "none"
        addr = (lot["address"].replace(" ARCADIA CA", ",").split(",")[0].strip() if lot and lot["address"]
                else v[0]["address"])
        inst = [p["installer"] for p in new if p["installer"]]
        kws = [float(m.group(1)) for p in new for m in [KW.search(p["desc"])] if m and float(m.group(1)) < 100]
        rows.append((key, "" if key.startswith("addr:") else key, addr, _street(addr), lat, lon, spot,
                     (new[0]["date"][:4] if new else ""), (inst[0] if inst else ""),
                     ", ".join(dict.fromkeys(i for p in v if (i := p["installer"]))),
                     int(bool(bat)), (bat[0]["date"] if bat else ""), (kws[-1] if kws else None),
                     "new system" if new else "seen on another permit",
                     json.dumps([{k: p[k] for k in ("date", "permit", "section", "kind", "installer", "desc")}
                                 for p in v]),
                     *(named.get(key, ("", "", ""))[1::-1])))
    DB.parent.mkdir(parents=True, exist_ok=True)
    tmp = DB.with_suffix(".building")
    tmp.unlink(missing_ok=True)
    con = sqlite3.connect(tmp)
    con.executescript(SCHEMA)
    con.executemany("INSERT INTO homes VALUES (" + ",".join("?" * 17) + ")", rows)
    reports = sorted(p.stem for p in (WORK / "pdf").glob("*.pdf"))
    last = max(p["date"] for p in ps) if ps else ""
    first = min(p["date"] for p in ps) if ps else ""
    con.executemany("INSERT INTO meta VALUES (?,?)", [("first", first), ("last", last),
                                                        ("reports", str(len(reports))), ("built", time.strftime("%Y-%m-%d"))])
    con.commit()
    con.close()
    tmp.replace(DB)
    return {"permits": len(ps), "homes": len(rows), "battery": sum(r[10] for r in rows),
            "on_house": sum(r[6] == "house" for r in rows), "no_location": sum(r[6] == "none" for r in rows),
            "first": first, "last": last}


def db_path() -> Path | None:
    return DB if DB.exists() else (SHIPPED if SHIPPED.exists() else None)


if __name__ == "__main__":
    print(build())
