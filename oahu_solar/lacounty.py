"""Unincorporated LA County areas (Rowland Heights, ...): homes with a solar permit, and whether a battery permit is
on record. Built from LA County Public Works' EPIC-LA case history (a public ArcGIS feature service, 2018 - today).

The county data has no contractor, so the installer is unknown here. Homes are placed on the house the same way as
Arcadia (LA County parcel + building maps, see arcadia.py). Same `homes` table as arcadia.db, so the same page shows it.

    python -m oahu_solar.lacounty                 # every area in AREAS
    python -m oahu_solar.lacounty rowland         # one area
"""
from __future__ import annotations

import json
import re
import sqlite3
import sys
import time
import urllib.parse
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

from . import arcadia as A
from . import config as C

EPIC = ("https://services.arcgis.com/RmCCgQtiZLDCtblq/arcgis/rest/services/EPIC-LA_Case_History_view/"
        "FeatureServer/0/query")
# slug: the name EPIC-LA's addresses use ("19369 Springport Drive, Rowland Heights CA 91748")
AREAS = {"rowland": "Rowland Heights", "hacienda": "Hacienda Heights", "sanjose": "San Jose Hills",
         "valinda": "Valinda", "westpuente": "West Puente Valley", "lahabra": "La Habra Heights",
         "brea": "Brea", "fontana": "Fontana", "yorbalinda": "Yorba Linda", "ontario": "Ontario",
         "diamondbar": "Diamond Bar"}
# Cities on a CityView portal: permits read property by property (no contractor shown). saved as data/cityview/<slug>.jsonl
CITYVIEW = {"diamondbar": "https://cvweb.diamondbarca.gov"}
# Cities whose Accela permit site names the contractor: every permit pulled under Sunrun's license (CSLB 750184)
ACA = {"brea": "BREA", "fontana": "FONTANA", "yorbalinda": "YORBALINDA", "ontario": "ONT"}
SB_LOCATOR = ("https://maps.sbcounty.gov/arcgis/rest/services/Locator/SBCounty_Locator_v2/GeocodeServer/"
              "findAddressCandidates")
SB_COUNTY = {"fontana", "ontario"}   # San Bernardino County: its own geocoder knows new tract streets the Census misses
ACA_NO_DESC: set[str] = set()  # cities whose site shows no job description at all (battery can't be told)
ACA_DIR = C.DATA_DIR / "sunrun"
# A solar-home list (from Terros) joined to EPIC-LA permits. NOT Sunrun-only: it holds nearly every solar permit in
# each area, so the installer stays unknown
TERROS = C.DATA_DIR / "lacounty" / "terros_sunrun.csv"
WORK = C.DATA_DIR / "lacounty"
SHIPPED = Path(__file__).resolve().parent.parent / "deploy" / "data"

DEAD = {"Void", "Canceled", "Denied", "Rejected", "Withdrawn", "Expired"}
NOT_HOMES = {"Excavation", "Encroachment", "Roof Mount Commercial"}
SOLAR_CLASS = re.compile(r"Roof Mount Residential|Ground Mount Residential|Solar Photovoltaic", re.I)
BAT_CLASS = re.compile(r"\bESS\b|Storage Battery", re.I)
PV = re.compile(r"SOLAR|PHOTO\s?VOLTAIC|\bPV\b|\bMODULES?\b", re.I)
BAT = re.compile(r"BATTER|POWERWALL|ENERGY\s+STORAGE|\bESS\b|ENCHARGE|\bRESU\b|ENERGY\s+BANK|\d\s*KWH", re.I)
NO_BAT = re.compile(r"\b(NO|WITHOUT|W/O)\s+(\w+\s+){0,2}(BATTER\w*|ESS|ENERGY\s+STORAGE|STORAGE)|BATTERY[- ]READY|"
                    r"(BATTER\w*|ESS|ENERGY\s+STORAGE)[^.*]{0,30}(UNDER\s+)?SEPARATE\s+PERMIT", re.I)
EXISTING = re.compile(r"(R\s?&\s?R|REMOVE|RE-?INSTALL|DETACH|UNDER|EXISTING|\(E\)|ARRAY\s+LOCATION)[^.]{0,40}"
                      r"(SOLAR|PV)|REROOF|RE-ROOF", re.I)


def _get(where: str) -> list[dict]:
    rows, off = [], 0
    while True:
        q = urllib.parse.urlencode({"where": where, "outFields": "*", "returnGeometry": "true", "outSR": 4326,
                                    "f": "json", "resultOffset": off, "resultRecordCount": 2000})
        d = json.loads(A._get(EPIC + "?" + q, timeout=120))
        if "error" in d:
            raise RuntimeError(d["error"])
        feats = d.get("features", [])
        rows += feats
        off += len(feats)
        if not feats or not d.get("exceededTransferLimit"):
            return rows
        time.sleep(0.5)


def fetch(area: str) -> list[dict]:
    words = ["SOLAR", "PHOTOVOLTAIC", " PV", "BATTER", "POWERWALL", "ENERGY STORAGE", " ESS"]
    any_word = " OR ".join(f"upper(DESCRIPTION) LIKE '%{w}%'" for w in words)
    where = (f"upper(MAIN_ADDRESS) LIKE '%, {area.upper()} CA%' AND MODULENAME = 'PermitManagement' AND "
             f"({any_word} OR upper(WORKCLASS_NAME) LIKE '%SOLAR%' OR upper(WORKCLASS_NAME) LIKE '%STORAGE%')")
    return _get(where)


def _date(ms) -> str:
    return datetime.fromtimestamp(ms / 1000, timezone.utc).strftime("%Y-%m-%d") if ms else ""


def kind(a: dict) -> str | None:
    """'solar', 'solar+battery', 'battery', 'solar_seen' (a re-roof etc. mentioning panels already there) or None."""
    wc, desc = a.get("WORKCLASS_NAME") or "", a.get("DESCRIPTION") or ""
    bat = bool(BAT_CLASS.search(wc) or (BAT.search(desc) and not NO_BAT.search(desc)))
    if SOLAR_CLASS.search(wc) or (wc in ("Complex", "Simple") and PV.search(desc) and not EXISTING.search(desc)):
        return "solar+battery" if bat else "solar"
    if bat:
        return "battery"
    if PV.search(desc):
        return "solar_seen"
    return None


def permits(area: str) -> list[dict]:
    out = []
    for f in fetch(area):
        a = f["attributes"]
        if a.get("STATUS") in DEAD or a.get("WORKCLASS_NAME") in NOT_HOMES or not a.get("MAIN_AIN"):
            continue
        k = kind(a)
        if not k:
            continue
        out.append({"apn": str(a["MAIN_AIN"]).strip(), "address": (a.get("MAIN_ADDRESS") or "").split(",")[0].strip(),
                    "date": _date(a.get("ISSUANCE_DATE") or a.get("APPLY_DATE")), "permit": a.get("CASENUMBER") or "",
                    "section": a.get("WORKCLASS_NAME") or "", "kind": k, "installer": "",
                    "status": a.get("STATUS") or "",
                    "desc": re.sub(r"\s+", " ", a.get("DESCRIPTION") or "").strip()[:300]})
    return sorted(out, key=lambda p: p["date"])


def db_file(slug: str) -> Path:
    return C.DATA_DIR / f"lacounty_{slug}.db"


def build(slug: str = "rowland") -> dict:
    area = AREAS[slug]
    work = WORK / slug
    work.mkdir(parents=True, exist_ok=True)
    ps = permits(area)
    by = defaultdict(list)
    for p in ps:
        by[p["apn"]].append(p)
    by = {k: v for k, v in by.items() if any(p["kind"] != "battery" for p in v)}  # only homes with solar on record

    lots_file = work / "parcels.json"
    lots = json.loads(lots_file.read_text()) if lots_file.exists() else {}
    missing = sorted(a for a in by if a not in lots)
    if missing:
        lots.update(A.parcels(missing))
        lots_file.write_text(json.dumps(lots))
    bl_file = work / "buildings.json"
    houses = json.loads(bl_file.read_text()) if bl_file.exists() else {}
    todo = {a: lots[a] for a in lots if a in by and a not in houses}
    if todo:
        houses.update({a: list(v) for a, v in A.buildings(todo).items()})
        bl_file.write_text(json.dumps(houses))

    rows = []
    for apn, v in by.items():
        lot = lots.get(apn)
        if lot and lot["use"] and lot["use"] != "Residential":
            continue
        new = [p for p in v if p["kind"] in ("solar", "solar+battery")]
        bat = [p for p in v if p["kind"] in ("battery", "solar+battery")]
        if apn in houses:
            (lon, lat), spot = houses[apn], "house"
        elif lot:
            (lon, lat), spot = A._centroid(lot["ring"]), "lot"
        else:
            lat = lon = None
            spot = "none"
        addr = v[-1]["address"].upper()
        kws = [float(m.group(1)) for p in new for m in [A.KW.search(p["desc"])] if m and float(m.group(1)) < 100]
        rows.append((apn, apn, addr, A._street(addr), lat, lon, spot,
                     (new[0]["date"][:4] if new else ""), "", "",
                     int(bool(bat)), (bat[0]["date"] if bat else ""), (kws[-1] if kws else None),
                     "new system" if new else "seen on another permit",
                     json.dumps([{k: p[k] for k in ("date", "permit", "section", "kind", "installer", "desc")}
                                 for p in v]), "", ""))
    db = db_file(slug)
    tmp = db.with_suffix(".building")
    tmp.unlink(missing_ok=True)
    con = sqlite3.connect(tmp)
    con.executescript(A.SCHEMA)
    con.executemany("INSERT INTO homes VALUES (" + ",".join("?" * 17) + ")", rows)
    first = min((p["date"] for p in ps if p["date"]), default="")
    last = max((p["date"] for p in ps), default="")
    con.executemany("INSERT INTO meta VALUES (?,?)", [("first", first), ("last", last), ("area", area),
                                                        ("built", time.strftime("%Y-%m-%d"))])
    con.commit()
    con.close()
    tmp.replace(db)
    return {"area": area, "permits": len(ps), "homes": len(rows), "battery": sum(r[10] for r in rows),
            "on_house": sum(r[6] == "house" for r in rows), "no_location": sum(r[6] == "none" for r in rows),
            "first": first, "last": last}


def build_terros(slug: str, src: Path = TERROS) -> dict:
    """Homes on the Terros solar list for one area (installer unknown), battery from the list's storage evidence (plus,
    where we have it, our own EPIC-LA battery check)."""
    import csv
    area = AREAS[slug]
    rows_in = [r for r in csv.DictReader(open(src, encoding="utf-8-sig")) if r["community"] == area]
    ours = {}
    if db_file(slug).exists() and slug == "rowland":
        con = sqlite3.connect(db_file(slug))
        ours = dict(con.execute("SELECT apn, has_battery FROM homes WHERE installer = ''"))
        con.close()
    by = defaultdict(list)
    for r in rows_in:
        by[r["parcel_ain"].strip() or r["street_address"].upper()].append(r)
    work = WORK / slug
    work.mkdir(parents=True, exist_ok=True)
    apns = [a for a in by if a.isdigit()]
    lots_file = work / "parcels.json"
    lots = json.loads(lots_file.read_text()) if lots_file.exists() else {}
    if missing := [a for a in apns if a not in lots]:
        lots.update(A.parcels(missing))
        lots_file.write_text(json.dumps(lots))
    bl_file = work / "buildings.json"
    houses = json.loads(bl_file.read_text()) if bl_file.exists() else {}
    if todo := {a: lots[a] for a in apns if a in lots and a not in houses}:
        houses.update({a: list(v) for a, v in A.buildings(todo).items()})
        bl_file.write_text(json.dumps(houses))
    out = []
    for key, v in by.items():
        multi = len({r["street_address"] for r in v}) > 1   # several units on one parcel: keep the list's own pins
        r = max(v, key=lambda x: x["first_solar_issue_date"])
        bat_rows = [x for x in v if x["storage_evidence"] != "No match found"]
        bat = bool(bat_rows) or bool(ours.get(key))
        if key in houses and not multi:
            (lon, lat), spot = houses[key], "house"
        elif r["latitude"]:
            lat, lon, spot = float(r["latitude"]), float(r["longitude"]), "lot"
        else:
            lat = lon = None
            spot = "none"
        addr = re.sub(r"\s+", " ", r["street_address"]).strip().upper()
        permits = [{"date": x["first_solar_issue_date"], "permit": x["solar_permits"], "section": "Solar",
                    "kind": "solar", "installer": "",
                    "desc": f"Solar permit {x['solar_permit_status'].lower()}"
                            + (f", finaled {x['latest_finaled_solar_completion']}" if x["latest_finaled_solar_completion"] else "")}
                   for x in v]
        permits += [{"date": x["storage_permit_issue_date"], "permit": x["storage_permit"], "section": "Battery",
                     "kind": "battery", "installer": "", "desc": x["storage_evidence"]} for x in bat_rows]
        bdate = min((x["storage_permit_issue_date"] for x in bat_rows), default="") or ("on record" if bat else "")
        out.append((key, key if key.isdigit() else "", addr, A._street(addr), lat, lon, spot,
                    min(x["first_solar_issue_date"] for x in v)[:4], "", "", int(bat), bdate, None,
                    "new system", json.dumps(sorted(permits, key=lambda p: p["date"])), "", ""))
    dates = [x["first_solar_issue_date"] for x in rows_in if x["first_solar_issue_date"]]
    db = db_file(slug)
    tmp = db.with_suffix(".building")
    tmp.unlink(missing_ok=True)
    con = sqlite3.connect(tmp)
    con.executescript(A.SCHEMA)
    con.executemany("INSERT INTO homes VALUES (" + ",".join("?" * 17) + ")", out)
    con.executemany("INSERT INTO meta VALUES (?,?)", [("first", min(dates)), ("last", max(dates)), ("area", area),
                                                        ("source", "list"), ("built", time.strftime("%Y-%m-%d"))])
    con.commit()
    con.close()
    tmp.replace(db)
    return {"area": area, "homes": len(out), "battery": sum(o[10] for o in out),
            "on_house": sum(o[6] == "house" for o in out), "no_location": sum(o[6] == "none" for o in out)}


ACA_DEAD = re.compile(r"Void|Withdrawn|Denied|Expired|Cancel", re.I)
ACA_BIG = re.compile(r"APARTMENT|COMMERCIAL|CARPORT|\bBUILDINGS?\s*(\d|TOTAL)|UNIT\s*#|\bHOA\b|CHURCH|SCHOOL", re.I)
ACA_SOLAR = re.compile(r"SOLAR|PHOTO\s?VOLTAIC|\bPV\b|\bMODULES?\b", re.I)


def build_aca(slug: str) -> dict:
    """One home per address from the Sunrun permits on a city's Accela site (aca-prod.accela.com/<AGENCY>), saved as
    data/sunrun/<slug>.json by the scraper. Pins from the Census geocoder (on the street, about the right house)."""
    area, agency = AREAS[slug], ACA[slug]
    recs = []
    for r in json.loads((ACA_DIR / f"{slug}.json").read_text()):   # column names differ between cities
        r = {**r, "Date": r.get("Date") or r.get("Date Opened", ""),
             "Record Type": r.get("Record Type") or r.get("Type", ""),
             "Status": next((v for k, v in r.items() if "Status" in k), ""),
             # Yorba Linda shows no description, but its project names say "PV SYSTEM < 10 KW & ESS"
             "Description": r.get("Description") or r.get("Project Name", "")}
        if r.get("Address") and r["Date"] and not ACA_DEAD.search(r["Status"]):
            recs.append(r)
    by = defaultdict(list)
    for r in recs:
        addr = re.sub(rf"\s+{re.escape(area)}\s+CA\s+\d{{5}}.*$", "", r["Address"].split(",")[0], flags=re.I)
        addr = re.sub(r"\s+", " ", addr).strip().upper()
        by[addr].append(r)
    geo_file = ACA_DIR / f"{slug}_geo.json"
    geo = json.loads(geo_file.read_text()) if geo_file.exists() else {}
    unit = re.compile(r"(\b(?:WAY|ST|AVE?|DR|LN|CT|PL|RD|CIR|BLVD|TER|TRL|LOOP|PKWY))\s+(?:#|UNIT|APT|STE)?\s*\d+[A-Z]?$")
    if todo := {str(i): a for i, a in enumerate(by) if not geo.get(a)}:   # retry earlier misses too
        got = A.census({k: unit.sub(r"\1", a) for k, a in todo.items()}, city=area)
        geo.update({todo[k]: list(v) for k, v in got.items()})
        geo.update({a: None for a in todo.values() if a not in geo})
        geo_file.write_text(json.dumps(geo))
    if slug in SB_COUNTY:
        for a in [a for a in by if not geo.get(a)]:
            street = unit.sub(r"\1", a)
            q = urllib.parse.urlencode({"SingleLine": f"{street}, {area}, CA", "outSR": 4326,
                                        "maxLocations": 1, "f": "json"})
            try:
                c = (json.loads(A._get(SB_LOCATOR + "?" + q, timeout=60)).get("candidates") or [None])[0]
            except Exception:
                c = None
            if c and c.get("score", 0) >= 90:
                geo[a] = [c["location"]["x"], c["location"]["y"]]
            time.sleep(0.2)
        geo_file.write_text(json.dumps(geo))
    out = []
    for addr, v in by.items():
        ps = []
        for r in sorted(v, key=lambda r: datetime.strptime(r["Date"], "%m/%d/%Y")):
            d = r.get("Description", "")
            bat = bool(BAT.search(d) and not NO_BAT.search(d))
            sol = bool(ACA_SOLAR.search(r.get("Record Type", "") + " " + d)) and not EXISTING.search(d)
            k = "solar+battery" if sol and bat else "solar" if sol else "battery" if bat else "solar_seen"
            ps.append({"date": datetime.strptime(r["Date"], "%m/%d/%Y").strftime("%Y-%m-%d"),
                       "permit": r["Record Number"], "section": r.get("Record Type", ""), "kind": k,
                       "installer": "Sunrun", "desc": re.sub(r"\s+", " ", d)[:300], "link": r.get("_link", "")})
        new = [p for p in ps if p["kind"] in ("solar", "solar+battery")]
        bats = [p for p in ps if "battery" in p["kind"]]
        if any(ACA_BIG.search(p["desc"]) or any(float(m) > 30 for m in A.KW.findall(p["desc"])) for p in ps):
            continue                                        # apartments / commercial: not a door to knock
        g = geo.get(addr)
        lon, lat = g if g else (None, None)
        # no battery mentioned, and every permit is silent (blank description): battery unknown, not "none"
        silent = not bats and all(not p["desc"].strip() for p in ps)
        kws = [float(m.group(1)) for p in new for m in [A.KW.search(p["desc"])] if m and float(m.group(1)) < 100]
        out.append((f"{slug}:{addr}", "", addr, A._street(addr), lat, lon, "street" if g else "none",
                    (new[0]["date"][:4] if new else ""), "Sunrun", "Sunrun", int(bool(bats)),
                    (bats[0]["date"] if bats else ""), (kws[-1] if kws else None),
                    "battery unknown" if silent else "new system" if new else "seen on another permit",
                    json.dumps(ps), "", ""))
    dates = [p for o in out for p in [json.loads(o[14])[0]["date"]]]
    db = db_file(slug)
    tmp = db.with_suffix(".building")
    tmp.unlink(missing_ok=True)
    con = sqlite3.connect(tmp)
    con.executescript(A.SCHEMA)
    con.executemany("INSERT INTO homes VALUES (" + ",".join("?" * 17) + ")", out)
    con.executemany("INSERT INTO meta VALUES (?,?)", [("first", min(dates)), ("last", max(dates)), ("area", area),
                                                        ("source", "aca"), ("agency", agency),
                                                        ("battery_known", "0" if slug in ACA_NO_DESC else "1"),
                                                        ("built", time.strftime("%Y-%m-%d"))])
    con.commit()
    con.close()
    tmp.replace(db)
    return {"area": area, "permits": len(recs), "homes": len(out), "battery": sum(o[10] for o in out),
            "no_location": sum(o[6] == "none" for o in out)}


CV_DEAD = re.compile(r"Expired|Void|Withdrawn|Cancel|Denied|Revoked", re.I)


def build_cityview(slug: str) -> dict:
    """Solar homes from a CityView portal scrape (one JSON line per parcel: apn, address, permits with reference,
    workclass, status, date, desc). Installer unknown. Placed on the house via LA County's parcel + building maps."""
    area = AREAS[slug]
    by = {}
    for line in (C.DATA_DIR / "cityview" / f"{slug}.jsonl").read_text().splitlines():
        rec = json.loads(line)
        ps = []
        for p in rec["permits"]:
            if CV_DEAD.search(p.get("status", "")):
                continue
            k = kind({"WORKCLASS_NAME": "Complex" if p.get("workclass") != "Re-Roof" else "",
                      "DESCRIPTION": p.get("desc", "")})
            if k:
                d = p.get("date", "")
                ps.append({"date": f"{d[6:]}-{d[:2]}-{d[3:5]}" if len(d) == 10 else d, "permit": p["reference"],
                           "section": p.get("workclass", ""), "kind": k, "installer": "",
                           "desc": re.sub(r"\s+", " ", p.get("desc", ""))[:300]})
        if any(p["kind"] != "battery" for p in ps):
            by[rec["apn"]] = (rec["address"], sorted(ps, key=lambda p: p["date"]))
    work = WORK / slug
    work.mkdir(parents=True, exist_ok=True)
    lots_file, bl_file = work / "parcels.json", work / "buildings.json"
    lots = json.loads(lots_file.read_text()) if lots_file.exists() else {}
    if missing := [a for a in by if a not in lots]:
        lots.update(A.parcels(missing))
        lots_file.write_text(json.dumps(lots))
    houses = json.loads(bl_file.read_text()) if bl_file.exists() else {}
    if todo := {a: lots[a] for a in by if a in lots and a not in houses}:
        houses.update({a: list(v) for a, v in A.buildings(todo).items()})
        bl_file.write_text(json.dumps(houses))
    rows = []
    for apn, (address, v) in by.items():
        new = [p for p in v if p["kind"] in ("solar", "solar+battery")]
        bat = [p for p in v if "battery" in p["kind"]]
        lot = lots.get(apn)
        if apn in houses:
            (lon, lat), spot = houses[apn], "house"
        elif lot:
            (lon, lat), spot = A._centroid(lot["ring"]), "lot"
        else:
            lat = lon = None
            spot = "none"
        addr = re.sub(rf"\s+{re.escape(area)}\s+CA\s+\d{{5}}.*$", "", address, flags=re.I).strip().upper()
        kws = [float(m.group(1)) for p in new for m in [A.KW.search(p["desc"])] if m and float(m.group(1)) < 100]
        rows.append((apn, apn, addr, A._street(addr), lat, lon, spot, (new[0]["date"][:4] if new else ""), "", "",
                     int(bool(bat)), (bat[0]["date"] if bat else ""), (kws[-1] if kws else None),
                     "new system" if new else "seen on another permit", json.dumps(v), "", ""))
    dates = [p["date"] for _, v in by.values() for p in v if p["date"]]
    db = db_file(slug)
    tmp = db.with_suffix(".building")
    tmp.unlink(missing_ok=True)
    con = sqlite3.connect(tmp)
    con.executescript(A.SCHEMA)
    con.executemany("INSERT INTO homes VALUES (" + ",".join("?" * 17) + ")", rows)
    n = len((C.DATA_DIR / "cityview" / f"{slug}.jsonl").read_text().splitlines())
    con.executemany("INSERT INTO meta VALUES (?,?)", [("first", min(dates)), ("last", max(dates)), ("area", area),
                                                        ("source", "cityview"), ("checked", str(n)),
                                                        ("built", time.strftime("%Y-%m-%d"))])
    con.commit()
    con.close()
    tmp.replace(db)
    return {"area": area, "checked": n, "homes": len(rows), "battery": sum(r[10] for r in rows),
            "on_house": sum(r[6] == "house" for r in rows), "no_location": sum(r[6] == "none" for r in rows)}


def db_path(slug: str) -> Path | None:
    local, shipped = db_file(slug), SHIPPED / f"lacounty_{slug}.sqlite"
    return local if local.exists() else (shipped if shipped.exists() else None)


if __name__ == "__main__":
    args = sys.argv[1:]
    if args[:1] == ["cityview"]:          # python -m oahu_solar.lacounty cityview [slug ...]
        for s in args[1:] or list(CITYVIEW):
            print(build_cityview(s))
    elif args[:1] == ["aca"]:               # python -m oahu_solar.lacounty aca [slug ...]
        for s in args[1:] or list(ACA):
            print(build_aca(s))
    elif args[:1] == ["terros"]:            # python -m oahu_solar.lacounty terros [slug ...]
        for s in args[1:] or [a for a in AREAS if a not in ACA and a not in CITYVIEW and a != "rowland"]:
            print(build_terros(s))
    else:
        for s in args or [a for a in AREAS if a not in ACA and a not in CITYVIEW]:
            print(build(s))
