"""Permits whose main contractor is one of YOUR_BRANDS while the permit also names a separate electrical
contractor. The stored contractor_name prefers the electrician, so without this list those homes (e.g. Vivint jobs
wired by Norman R Stites or Paumalu Electric) would be missing from Sunrun Homes.

Rebuild after downloading a new permit file:  python -m oahu_solar.main_contractor
Only permit ids and the contractor's business name are kept (no addresses, licences or phone numbers)."""
from __future__ import annotations

import csv
import re
from pathlib import Path

from . import config as C

FILE = Path(__file__).resolve().parent / "main_contractor_brands.csv"


def build(raw_csv: Path | None = None) -> int:
    raw_csv = raw_csv or next(C.RAW_DIR.glob("honolulu_building_permits_*.csv"))
    brands = re.compile("|".join(map(re.escape, C.YOUR_BRANDS)), re.I)
    csv.field_size_limit(10**9)
    rows = []
    with open(raw_csv, newline="", encoding="utf-8", errors="replace") as f:
        for r in csv.DictReader(f):
            main = (r.get("contractor") or "").split("\n")[0].split(" / ")[0].strip().rstrip(" *")
            elec = (r.get("contractorelectrical") or "").strip()
            if brands.search(main) and elec and elec.upper() != "NONE" and not brands.search(elec):
                rows.append((r["objectid"], main))
    with open(FILE, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["objectid", "contractor"])
        w.writerows(sorted(rows, key=lambda x: int(x[0])))
    return len(rows)


def load() -> dict[str, str]:
    """{objectid: main contractor} ({} if the file isn't there)."""
    if not FILE.exists():
        return {}
    with open(FILE, newline="") as f:
        return {r["objectid"]: r["contractor"] for r in csv.DictReader(f)}


if __name__ == "__main__":
    print(build(), "permits written to", FILE)
