"""City & County of Honolulu building permits, Socrata dataset 4vab-c87q (DPP)."""
from __future__ import annotations

import csv
import hashlib
import json
import re
import shutil
import sys
import urllib.request
from datetime import datetime
from pathlib import Path
from typing import Iterator

from .. import config as C
from .base import PermitSource

UA = "OahuSolarLookup/0.1 (local research tool)"
csv.field_size_limit(min(sys.maxsize, 2**31 - 1))


def _date(s: str) -> str | None:
    s = (s or "").strip()
    if not s:
        return None
    for fmt in ("%m/%d/%Y", "%m/%d/%Y %I:%M:%S %p", "%Y-%m-%dT%H:%M:%S.%f", "%Y-%m-%d"):
        try:
            return datetime.strptime(s, fmt).strftime("%Y-%m-%d")
        except ValueError:
            continue
    m = re.match(r"(\d{1,2})/(\d{1,2})/(\d{4})", s)
    if m:
        return f"{m.group(3)}-{int(m.group(1)):02d}-{int(m.group(2)):02d}"
    return None


def _money(s: str):
    s = re.sub(r"[^0-9.\-]", "", s or "")
    try:
        return float(s) if s else None
    except ValueError:
        return None


def contractor_name(contractor: str, electrical: str) -> str:
    """Business name only. Addresses, licence numbers and phone numbers are NOT stored."""
    e = (electrical or "").strip()
    if e and e.upper() != "NONE":
        return e.rstrip(" *").strip()
    first = (contractor or "").split("\n")[0].split(" / ")[0].strip()
    if not first or first.upper().startswith("NONE"):
        return ""
    return first.rstrip(" *").strip()


class HonoluluBuildingPermits(PermitSource):
    source_id = "honolulu_dpp_4vab-c87q"
    label = C.DATASET_NAME
    url = C.DATASET_CSV_URL

    def download(self, dest: Path, log=print) -> Path:
        dest.parent.mkdir(parents=True, exist_ok=True)
        tmp = dest.with_suffix(".downloading")
        last_err = None
        for url in (C.DATASET_CSV_URL, C.DATASET_CSV_URL_ALT):
            try:
                log(f"Downloading {url}")
                req = urllib.request.Request(url, headers={"User-Agent": UA})
                with urllib.request.urlopen(req, timeout=1800) as r, tmp.open("wb") as fh:
                    ctype = r.headers.get("Content-Type", "")
                    if "csv" not in ctype and "octet" not in ctype:
                        raise RuntimeError(f"unexpected content type {ctype!r}")
                    shutil.copyfileobj(r, fh, length=1 << 20)
                log(f"Downloaded {tmp.stat().st_size:,} bytes")
                return tmp
            except Exception as e:  # noqa: BLE001
                last_err = e
                log(f"  download failed: {e}")
        raise RuntimeError(f"All official download endpoints failed: {last_err}")

    @staticmethod
    def expected_count(log=print) -> int | None:
        try:
            req = urllib.request.Request(C.DATASET_COUNT_URL, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=60) as r:
                return int(json.loads(r.read())[0]["n"])
        except Exception as e:  # noqa: BLE001
            log(f"  (could not query official row count: {e})")
            return None

    def validate(self, path: Path, log=print, expected_rows: int | None = None) -> dict:
        """Reject HTML/JSON error bodies, missing columns, truncated files."""
        with path.open("rb") as fh:
            head = fh.read(4096)
        txt = head.decode("utf-8", "replace").lstrip()
        if txt.startswith("<") or txt.startswith("{") or txt.startswith("["):
            raise ValueError("Download is an HTML/JSON response, not CSV")
        sha = hashlib.sha256()
        with path.open("rb") as fh:
            for chunk in iter(lambda: fh.read(1 << 20), b""):
                sha.update(chunk)
        with path.open(newline="", encoding="utf-8") as fh:
            reader = csv.reader(fh)
            header = next(reader)
            missing = [c for c in C.REQUIRED_COLUMNS if c not in header]
            if missing:
                raise ValueError(f"Missing expected columns: {missing}")
            width = len(header)
            rows = bad = 0
            for row in reader:
                rows += 1
                if len(row) != width:
                    bad += 1
        if bad:
            raise ValueError(f"{bad} malformed rows (column count mismatch)")
        if rows < C.MIN_EXPECTED_ROWS:
            raise ValueError(f"Only {rows} rows; expected at least {C.MIN_EXPECTED_ROWS}")
        if expected_rows is not None and rows != expected_rows:
            raise ValueError(f"Row count {rows} != official API count {expected_rows}")
        info = {"rows": rows, "columns": width, "header": header, "sha256": sha.hexdigest(),
                "bytes": path.stat().st_size}
        log(f"Validated CSV: {rows:,} rows x {width} columns")
        return info

    def iter_records(self, path: Path) -> Iterator[dict]:
        with path.open(newline="", encoding="utf-8") as fh:
            for r in csv.DictReader(fh):
                yield {
                    "source_id": self.source_id,
                    "objectid": int(r["objectid"]),
                    "permit_no": (r.get("buildingpermitno") or "").strip(),
                    "app_no": (r.get("externalfilenum") or "").strip(),
                    "external_id": (r.get("externalid") or "").strip(),
                    "address_raw": (r.get("address") or "").strip(),
                    "joblocation_raw": (r.get("joblocation") or "").strip(),
                    "jobaddress_raw": (r.get("jobaddress") or "").strip(),
                    "tmk_raw": (r.get("tmk") or "").strip(),
                    "proposeduse": (r.get("proposeduse") or "").strip(),
                    "otherwork": (r.get("otherwork") or "").strip(),
                    "permit_type": (r.get("buildingpermittype") or "").strip(),
                    "structurecode": (r.get("structurecode") or "").strip(),
                    "occupancy": (r.get("occupancygroupassessed") or "").strip(),
                    "commercialresidential": (r.get("commercialresidential") or "").strip(),
                    "statusdescription": (r.get("statusdescription") or "").strip(),
                    "statusid": (r.get("statusid") or "").strip(),
                    "issuedate": _date(r.get("issuedate")),
                    "createddate": _date(r.get("createddate")),
                    "completeddate": _date(r.get("completeddate")),
                    "solar_flag": (r.get("solar") or "").strip(),
                    "pv_flag": (r.get("solarvpinstallation") or "").strip(),
                    "electricalwork": (r.get("electricalwork") or "").strip(),
                    "plumbingwork": (r.get("plumbingwork") or "").strip(),
                    "estimated_value": _money(r.get("estimatedvalueofwork")),
                    "contractor_name": contractor_name(r.get("contractor"), r.get("contractorelectrical")),
                    "contractor_electrical": (r.get("contractorelectrical") or "").strip(),
                }
