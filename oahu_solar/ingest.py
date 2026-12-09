"""Build permits.db from the downloaded source CSV.

The database is always rebuilt into a temporary file and atomically swapped in only after
validation, so ingestion is idempotent and a failed refresh never damages the live database.
"""
from __future__ import annotations

import csv
import json
import math
import os
import shutil
import sqlite3
import time
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path

from rapidfuzz import fuzz

from . import config as C
from .classify import classify_permit, status_category, summarize_property
from .normalize import SUFFIXES, exact_form, normalize_tmk, parse_address, tmk_consistent
from .permits_db import INDEXES, SCHEMA
from .sources.honolulu import HonoluluBuildingPermits

PERMIT_COLS = ["objectid", "source_id", "permit_no", "app_no", "external_id", "address_raw",
               "joblocation_raw", "jobaddress_raw", "tmk_raw", "tmks", "proposeduse", "otherwork",
               "permit_type", "structurecode", "occupancy", "commercialresidential",
               "statusdescription", "statusid", "status_category", "issuedate", "createddate",
               "completeddate", "permit_date", "solar_flag", "pv_flag", "electricalwork",
               "plumbingwork", "estimated_value", "contractor_name", "contractor_electrical"]
CLASS_COLS = ["objectid", "pv_install", "pv_removal", "pv_reinstall", "pv_expansion", "battery_install",
              "battery_removal", "battery_excluded", "solar_thermal", "rules", "keywords", "reason"]


def _haversine_m(a, b):
    lat1, lon1, lat2, lon2 = map(math.radians, (a[0], a[1], b[0], b[1]))
    h = math.sin((lat2 - lat1) / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin((lon2 - lon1) / 2) ** 2
    return 2 * 6371000 * math.asin(math.sqrt(h))


def _conflict(p1, p2) -> bool:
    """True when two parsed addresses are genuinely different properties (different house
    number, clearly different street, or a different dwelling unit). Spelling-only differences are
    not. p1 is the permit's primary (job location) address: when it names a unit, the permit is for
    that unit, so the parcel's other units, or its unit-less address, are only secondary links."""
    if p1.house != p2.house:
        return True
    if p1.unit and p1.unit != p2.unit:
        return True
    return fuzz.ratio(p1.street, p2.street) < 85


def link_addresses(rec: dict, tmks: list[str]):
    """Decide which normalized addresses a permit belongs to.

    Priority: ``joblocation`` (applicant-entered job site, the most specific) > ``address``
    (the DPP parcel address, which on multi-dwelling lots is often the lot's main address)
    > ``jobaddress``.  Variants whose TMK *zone* contradicts the permit TMK are rejected
    (kept only as alias hints).  Returns (links, rejected):
      links = {key: (parsed, [fields], tmk_check, secondary)} where secondary=1 means the
      field names a *different* house/street than the primary address of the permit.
    """
    cands = {}
    for src in ("joblocation_raw", "address_raw", "jobaddress_raw"):
        raw = rec.get(src) or ""
        if not raw:
            continue
        p = parse_address(raw)
        if not p.valid:
            continue
        name = src.replace("_raw", "")
        if p.key in cands:
            cands[p.key][1].append(name)
        else:
            checks = [tmk_consistent(p, t) for t in tmks]
            chk = True if any(c is True for c in checks) else (
                False if checks and all(c is False for c in checks) else None)
            cands[p.key] = (p, [name], chk)
    if not cands:
        return {}, {}
    rejected = {}
    if any(v[2] is not False for v in cands.values()):
        rejected = {k: v for k, v in cands.items() if v[2] is False}
        cands = {k: v for k, v in cands.items() if v[2] is not False}
    keys = list(cands)
    primary = cands[keys[0]][0]
    links = {}
    for k in keys:
        p, srcs, chk = cands[k]
        links[k] = (p, srcs, chk, int(k != keys[0] and _conflict(primary, p)))
    return links, rejected


def _merge_missing_suffix(links_by_prop, prop_parsed, prop_tmk_counter, aliases) -> int:
    """A job location typed without its street type ("926A Kaipii") is folded into the one property with
    the same house number, unit and street plus a street type ("926-A KAIPII ST"). Only when exactly one
    such property exists; otherwise both stay separate."""
    abbrs = set(SUFFIXES.values())
    by_stem = defaultdict(list)
    for key in links_by_prop:
        house, street, unit = key.split("|")
        toks = street.split()
        if len(toks) >= 2 and toks[-1] in abbrs:
            by_stem[(house, " ".join(toks[:-1]), unit)].append(key)
    remap = {}
    for key in links_by_prop:
        house, street, unit = key.split("|")
        if street.split()[-1:] and street.split()[-1] in abbrs:
            continue
        cands = by_stem.get((house, street, unit), [])
        if len(cands) == 1:
            remap[key] = cands[0]
    for src, dst in remap.items():
        have = {o: i for i, (o, *_r) in enumerate(links_by_prop[dst])}
        for o, srcs, chk, shared in links_by_prop.pop(src):
            if o in have:
                i = have[o]
                o2, s2, c2, sh2 = links_by_prop[dst][i]
                links_by_prop[dst][i] = (o2, ",".join(dict.fromkeys((s2 + "," + srcs).split(","))), c2, sh2 and shared)
            else:
                links_by_prop[dst].append((o, srcs, chk, shared))
        prop_parsed.pop(src, None)
        prop_tmk_counter[dst].update(prop_tmk_counter.pop(src, Counter()))
    if remap:
        for a in [a for a in aliases if a[1] in remap]:
            aliases.discard(a)
            aliases.add((a[0], remap[a[1]], a[2]))
    return len(remap)


def load_parcels(con: sqlite3.Connection, log=print) -> int:
    if not C.PARCEL_CSV.exists():
        log(f"(no parcel centroid file at {C.PARCEL_CSV}; map coordinates will be pending. "
            f"Run scripts/download_parcels.py)")
        return 0
    with C.PARCEL_CSV.open(newline="") as fh:
        rows = [(r["tmk"], float(r["lat"]), float(r["lon"]), float(r["gisacres"]) if r["gisacres"] else None)
                for r in csv.DictReader(fh)]
    con.executemany("INSERT OR REPLACE INTO parcel_centroids VALUES (?,?,?,?)", rows)
    log(f"Loaded {len(rows):,} official parcel centroids")
    return len(rows)


def build_database(csv_path: Path, out_db: Path, source=None, download_info: dict | None = None,
                   log=print) -> dict:
    source = source or HonoluluBuildingPermits()
    t0 = time.time()
    if out_db.exists():
        out_db.unlink()
    con = sqlite3.connect(out_db)
    con.executescript(SCHEMA)

    permit_rows, class_rows = [], []
    links_by_prop: dict[str, list] = defaultdict(list)
    prop_parsed: dict[str, object] = {}
    prop_tmk_counter: dict[str, Counter] = defaultdict(Counter)
    aliases = set()
    permit_info = {}
    stats = Counter()
    dates = []

    for rec in source.iter_records(csv_path):
        stats["records"] += 1
        tmks = normalize_tmk(rec["tmk_raw"])
        rec["tmks"] = ",".join(tmks)
        rec["status_category"] = status_category(rec["statusdescription"])
        rec["permit_date"] = rec["issuedate"] or rec["createddate"]
        if rec["createddate"]:
            dates.append(rec["createddate"])
        cl = classify_permit(rec["proposeduse"], rec["otherwork"], rec["pv_flag"], rec["solar_flag"],
                             rec["statusdescription"], rec.get("electricalwork"), rec.get("plumbingwork"))
        permit_rows.append(tuple(rec[c] for c in PERMIT_COLS))
        class_rows.append((rec["objectid"], int(cl.pv_install), int(cl.pv_removal), int(cl.pv_reinstall),
                           int(cl.pv_expansion), int(cl.battery_install), int(cl.battery_removal),
                           int(cl.battery_excluded), int(cl.solar_thermal), ",".join(cl.rules),
                           ", ".join(cl.keywords), cl.reason))
        stats["pv_install"] += cl.pv_install
        stats["pv_removal"] += cl.pv_removal
        stats["pv_reinstall"] += cl.pv_reinstall
        stats["pv_expansion"] += cl.pv_expansion
        stats["battery_install"] += cl.battery_install
        stats["battery_removal"] += cl.battery_removal
        stats["battery_excluded"] += cl.battery_excluded
        stats["solar_thermal"] += cl.solar_thermal
        stats["combined_pv_battery"] += int(cl.pv_install and cl.battery_install)
        if not rec["address_raw"] and not rec["joblocation_raw"]:
            stats["missing_address"] += 1
        if not rec["proposeduse"] and not rec["otherwork"]:
            stats["missing_description"] += 1

        permit_info[rec["objectid"]] = {
            "pv_install": cl.pv_install, "pv_removal": cl.pv_removal, "pv_reinstall": cl.pv_reinstall,
            "pv_expansion": cl.pv_expansion, "battery_install": cl.battery_install,
            "battery_removal": cl.battery_removal, "status_category": rec["status_category"],
            "status_label": rec["statusdescription"], "permit_date": rec["permit_date"],
            "contractor_name": rec["contractor_name"],
        } if cl.relevant else None

        links, rejected = link_addresses(rec, tmks)
        if not links:
            stats["unlinkable_permits"] += 1
            if cl.pv_install or cl.battery_install:
                stats["unlinkable_relevant"] += 1
        stats["multi_address_permits"] += int(any(v[3] for v in links.values()))
        for key, (p, srcs, chk, shared) in links.items():
            prop_parsed.setdefault(key, p)
            chk_s = {True: "consistent", False: "inconsistent", None: "unknown"}[chk]
            links_by_prop[key].append((rec["objectid"], ",".join(srcs), chk_s, shared))
            if chk is not False:
                for t in tmks:
                    if tmk_consistent(p, t) is not False:
                        prop_tmk_counter[key][t] += 1
            for src in srcs:
                raw = rec[src + "_raw"]
                aliases.add((exact_form(raw), key, "exact"))
        for key, (p, srcs, chk) in rejected.items():
            stats["tmk_rejected_address_variants"] += 1
            for good_key in links:
                aliases.add((p.key, good_key, "tmk_conflict_variant"))

    stats["suffix_completed_properties"] = _merge_missing_suffix(links_by_prop, prop_parsed, prop_tmk_counter, aliases)
    log(f"Parsed and classified {stats['records']:,} permits in {time.time() - t0:.1f}s")
    con.executemany(f"INSERT INTO permits VALUES ({','.join('?' * len(PERMIT_COLS))})", permit_rows)
    con.executemany(f"INSERT INTO permit_class VALUES ({','.join('?' * len(CLASS_COLS))})", class_rows)
    del permit_rows, class_rows

    n_parcels = load_parcels(con, log)
    centroids = {r[0]: (r[1], r[2]) for r in con.execute("SELECT tmk, lat, lon FROM parcel_centroids")}

    # base addresses per TMK -> detect shared parcels (condos, multi-house lots)
    tmk_bases: dict[str, set] = defaultdict(set)
    for key, cnt in prop_tmk_counter.items():
        base = key.rsplit("|", 1)[0]
        for t in cnt:
            tmk_bases[t].add(base)

    prop_rows, pp_rows, tmk_rows = [], [], []
    cls_counter = Counter()
    geo_counter = Counter()
    for key, plinks in links_by_prop.items():
        p = prop_parsed[key]
        rel = [dict(permit_info[o], shared=bool(sh)) for o, _s, _c, sh in plinks if permit_info.get(o)]
        s = summarize_property(rel)
        flags = list(s.review_flags)
        tcount = prop_tmk_counter.get(key, Counter())
        tmks = [t for t, _ in tcount.most_common()]
        # coordinates from official parcel centroids
        lat = lon = None
        geo_tmk = ""
        with_c = [t for t in tmks if t in centroids]
        if not tmks:
            gs, gc, src = C.GEO_PENDING, "", "no TMK on permit records"
        elif not with_c:
            gs, gc, src = C.GEO_FAILED, "", "TMK not found in parcel layer"
        else:
            pts = [centroids[t] for t in with_c]
            spread = max(_haversine_m(pts[0], q) for q in pts)
            geo_tmk = with_c[0]
            if spread > 250:
                gs, gc, src = C.GEO_AMBIGUOUS, "low", f"permits reference {len(with_c)} TMKs {int(spread)} m apart"
                geo_tmk = ""
            else:
                lat, lon = centroids[geo_tmk]
                n_bases = len(tmk_bases.get(geo_tmk, ()))
                if n_bases <= 2:
                    gs, gc = C.GEO_VERIFIED, "high"
                    src = f"{C.PARCEL_SOURCE_LABEL}, TMK {geo_tmk}"
                else:
                    gs, gc = C.GEO_APPROX, "medium"
                    src = f"{C.PARCEL_SOURCE_LABEL}, TMK {geo_tmk} (parcel shared by {n_bases} addresses)"
        geo_counter[gs] += 1
        cls_counter[s.classification] += 1
        prop_rows.append((
            key, p.house, p.street, p.unit, p.base_key, p.display, p.zip, p.city, ",".join(tmks),
            len(plinks), s.n_solar_permits, s.n_battery_permits, s.solar_status, s.battery_status,
            s.classification, s.first_solar_date, s.latest_solar_date, s.first_battery_date,
            s.latest_battery_date, s.solar_contractor, s.solar_permit_status, s.battery_permit_status,
            int(s.has_pv_removal), int(s.has_battery_removal), int(s.has_pv_expansion),
            int(s.combined_install), json.dumps(flags), lat, lon, gs, gc, src, geo_tmk))
        pp_rows.extend((key, o, src_, chk, sh) for o, src_, chk, sh in plinks)
        tmk_rows.extend((key, t) for t in tmks)

    con.executemany(f"INSERT INTO properties VALUES ({','.join('?' * 33)})", prop_rows)
    con.executemany("INSERT OR IGNORE INTO property_permits VALUES (?,?,?,?,?)", pp_rows)
    con.executemany("INSERT OR IGNORE INTO property_tmks VALUES (?,?)", tmk_rows)
    con.executemany("INSERT OR IGNORE INTO address_aliases VALUES (?,?,?)", list(aliases))
    con.executescript(INDEXES)

    # metadata
    dl = download_info or {}
    pv_dates = [r[0] for r in con.execute(
        "SELECT p.permit_date FROM permits p JOIN permit_class c USING(objectid) WHERE c.pv_install=1 AND p.permit_date IS NOT NULL ORDER BY 1")]
    summary = {
        "source_id": source.source_id,
        "source_name": source.label,
        "source_url": source.url,
        "landing_page": C.DATASET_LANDING,
        "downloaded_at": dl.get("downloaded_at", ""),
        "csv_sha256": dl.get("sha256", ""),
        "csv_bytes": dl.get("bytes", ""),
        "ingested_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "total_records": stats["records"],
        "coverage_created_min": min(dates) if dates else "",
        "coverage_created_max": max(dates) if dates else "",
        "coverage_label": f"Records through {C.COVERAGE_END_LABEL}",
        "pv_install_permits": stats["pv_install"],
        "pv_removal_permits": stats["pv_removal"],
        "pv_reinstall_permits": stats["pv_reinstall"],
        "pv_expansion_permits": stats["pv_expansion"],
        "battery_install_permits": stats["battery_install"],
        "battery_removal_permits": stats["battery_removal"],
        "battery_excluded_mentions": stats["battery_excluded"],
        "combined_pv_battery_permits": stats["combined_pv_battery"],
        "solar_thermal_or_non_pv_solar": stats["solar_thermal"],
        "missing_address": stats["missing_address"],
        "missing_description": stats["missing_description"],
        "unlinkable_permits": stats["unlinkable_permits"],
        "suffix_completed_properties": stats["suffix_completed_properties"],
        "unlinkable_relevant_permits": stats["unlinkable_relevant"],
        "unclassifiable_records": stats["unlinkable_relevant"],
        "multi_address_permits": stats["multi_address_permits"],
        "tmk_rejected_address_variants": stats["tmk_rejected_address_variants"],
        "properties": len(prop_rows),
        "parcel_centroids": n_parcels,
        "earliest_pv_permit": pv_dates[0] if pv_dates else "",
        "latest_pv_permit": pv_dates[-1] if pv_dates else "",
        "property_classifications": dict(cls_counter),
        "property_geo_status": dict(geo_counter),
        "build_seconds": round(time.time() - t0, 1),
    }
    con.executemany("INSERT INTO ingest_meta VALUES (?,?)",
                    [(k, json.dumps(v) if isinstance(v, (dict, list)) else str(v)) for k, v in summary.items()])
    con.commit()
    # post-build validation
    n = con.execute("SELECT COUNT(*) FROM permits").fetchone()[0]
    dup = con.execute("SELECT COUNT(*) - COUNT(DISTINCT objectid) FROM permits").fetchone()[0]
    con.execute("PRAGMA journal_mode = DELETE")
    con.close()
    if n != stats["records"] or dup:
        raise RuntimeError(f"Post-build validation failed: {n} rows vs {stats['records']} parsed, {dup} duplicates")
    log(f"Built {out_db} in {time.time() - t0:.1f}s")
    return summary


def run_ingest(refresh: bool = False, skip_download: bool = False, csv_path: Path | None = None,
               check_official_count: bool = True, log=print) -> dict:
    """Download (if needed), validate, build into a temp DB, then atomically replace permits.db."""
    C.RAW_DIR.mkdir(parents=True, exist_ok=True)
    src = HonoluluBuildingPermits()
    target_csv = Path(csv_path) if csv_path else C.RAW_CSV
    meta_path = target_csv.with_suffix(".download.json")
    dl_info = json.loads(meta_path.read_text()) if meta_path.exists() else {}

    new_csv = None
    if refresh or (not target_csv.exists() and not skip_download):
        new_csv = src.download(target_csv, log=log)
        expected = src.expected_count(log) if check_official_count else None
        info = src.validate(new_csv, log=log, expected_rows=expected)  # raises -> live data untouched
        dl_info = {"downloaded_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                   "url": src.url, "rows": info["rows"], "sha256": info["sha256"], "bytes": info["bytes"],
                   "official_count": expected}
        csv_for_build = new_csv
    else:
        if not target_csv.exists():
            raise FileNotFoundError(f"{target_csv} missing; run without --skip-download")
        info = src.validate(target_csv, log=log)
        dl_info.setdefault("downloaded_at", datetime.fromtimestamp(target_csv.stat().st_mtime, timezone.utc).isoformat(timespec="seconds"))
        dl_info.update({"rows": info["rows"], "sha256": info["sha256"], "bytes": info["bytes"]})
        csv_for_build = target_csv

    tmp_db = C.PERMITS_DB.with_suffix(".building.db")
    summary = build_database(csv_for_build, tmp_db, source=src, download_info=dl_info, log=log)

    # swap in: keep one previous copy of DB and CSV
    if C.PERMITS_DB.exists():
        C.BACKUP_DIR.mkdir(parents=True, exist_ok=True)
        shutil.move(str(C.PERMITS_DB), str(C.BACKUP_DIR / "permits.previous.db"))
    os.replace(tmp_db, C.PERMITS_DB)
    if new_csv is not None:
        if target_csv.exists():
            shutil.move(str(target_csv), str(C.BACKUP_DIR / (target_csv.name + ".previous")))
        os.replace(new_csv, target_csv)
    meta_path.write_text(json.dumps(dl_info, indent=2))
    return summary
