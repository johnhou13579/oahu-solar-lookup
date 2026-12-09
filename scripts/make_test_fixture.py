"""Extract a small, real-data test fixture (tests/fixtures/permits_sample.csv) from the
downloaded dataset: every permit for a hand-picked set of properties covering each
classification / matching category.  Contractor text is reduced to the business name.

  python scripts/make_test_fixture.py
"""
import csv
import sqlite3
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from oahu_solar import config as C  # noqa: E402
from oahu_solar.sources.honolulu import contractor_name  # noqa: E402

BASES = [
    "44-10|NOHOKAI PL",        # PV + solar water heater permits
    "563-A|22ND AVE",          # PV + battery
    "1601|PUNAHOU ST",         # PV + battery, many permits, pending permits
    "92-1040|LUAWAINUI ST",    # battery only
    "95-221|KIPAPA DR",        # PV removal
    "3536|HARDING AVE",        # battery removal
    "99-54|NALOPAKA PL",       # only revoked/cancelled PV
    "728|ALA MOANA",           # issued-not-finalized PV
    "98-1030|MOANALUA RD",     # telecom battery (excluded)
    "41-1358|KUHIMANA ST",     # battery mention negated
    "91-318|PELELEU PL",       # PV expansion
    "89-980|NANAKULI AVE",     # permit lists two different houses
    "1001|WILDER AVE",         # several units at one address
    "2159|AHE ST",             # many PV permits
    "41-37|KAULU ST",          # leading-zero house number variant (41-037)
    "1440|KAPIOLANI BLVD",     # no solar/battery
    "3956|SIERRA DR",          # simple PV
    "91-1103|HUALEWA PL",      # simple PV, Ewa Beach
    "91-1641|HONOULIULI ST",   # many units
]

if __name__ == "__main__":
    con = sqlite3.connect(C.PERMITS_DB)
    ids = set()
    for b in BASES:
        for (o,) in con.execute(
                "SELECT pp.objectid FROM property_permits pp JOIN properties p USING(property_key) "
                "WHERE p.base_key = ?", (b + "|",)):
            ids.add(str(o))
    out = Path(__file__).resolve().parent.parent / "tests" / "fixtures" / "permits_sample.csv"
    out.parent.mkdir(parents=True, exist_ok=True)
    csv.field_size_limit(2**31 - 1)
    n = 0
    with C.RAW_CSV.open(newline="", encoding="utf-8") as fh, out.open("w", newline="", encoding="utf-8") as oh:
        r = csv.DictReader(fh)
        w = csv.DictWriter(oh, fieldnames=r.fieldnames)
        w.writeheader()
        for row in r:
            if row["objectid"] in ids:
                row["contractor"] = contractor_name(row["contractor"], "")
                for f in ("applicant", "planmaker"):
                    row[f] = ""
                w.writerow(row)
                n += 1
    print(f"wrote {n} real permit rows -> {out}")
