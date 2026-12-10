"""Battery permits from the City's new permit system (honolulu.my.site.com), all years.

The new system holds the permits moved over from the old one plus everything since (the old DPP site and the
open-data file stop in 2025). This pulls the permits that mention a battery through its public
search (the same search anyone can run at https://honolulu.my.site.com/s/, no login; robots.txt allows it),
politely — one request at a time with a pause — and saves them to data/portal_battery.json.

A permit is tied to a home only when its TMK *and* house number both match (see match()); never by street alone.

Run:  python -m oahu_solar.portal          (refresh; a few minutes)
"""
from __future__ import annotations

import json
import re
import time
import urllib.parse
import urllib.request
from pathlib import Path

from .dpp import battery_claimed

SITE = "https://honolulu.my.site.com"
AURA = (SITE + "/s/sfsites/aura?r=1&ui-search-components-forcesearch-scopedresultsdataprovider."
        "ScopedResultsDataProvider.getItems=1")
UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 14_0) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130 Safari/537.36"
ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "data" / "portal_battery.json"
SHIPPED = ROOT / "deploy" / "data" / "portal_battery.json.gz"
# One search for any battery wording, run once per 4-digit TMK prefix (zone, section, first plat digits) so no
# single search reaches the site's 2,200-hit limit; a prefix that still does is split into 5-digit ones.
QUERY = ('(battery OR batteries OR powerwall OR ESS OR encharge OR RESU OR "LG Chem" OR "energy storage" '
         'OR "storage system") AND {}*')
CAP = 2200
SINCE = ""  # every year: the new system also holds the permits moved over from the old one
DEAD = re.compile(r"cancel|withdr|void|denied|expired|revoked", re.I)
PAUSE = 1.0


def _context() -> dict:
    """The site's current framework/app ids (they change when Salesforce updates the site)."""
    req = urllib.request.Request(SITE + "/s/", headers={"User-Agent": UA})
    page = urllib.parse.unquote(urllib.request.urlopen(req, timeout=60).read().decode("utf-8", "replace"))
    fwuid = re.search(r'"fwuid":"([^"]+)"', page)
    app = re.search(r'"APPLICATION@markup://siteforce:communityApp":"([^"]+)"', page)
    if not (fwuid and app):
        raise RuntimeError("Couldn't read the permit site's page ids — the site may have changed.")
    return {"mode": "PROD", "fwuid": fwuid[1], "app": "siteforce:communityApp",
            "loaded": {"APPLICATION@markup://siteforce:communityApp": app[1]}, "dn": [], "globals": {}, "uad": True}


def search(ctx: dict, term: str, page: int = 1, size: int = 200) -> dict:
    msg = {"actions": [{
        "id": "1;a", "callingDescriptor": "UNKNOWN",
        "descriptor": "serviceComponent://ui.search.components.forcesearch.scopedresultsdataprovider."
                      "ScopedResultsDataProviderController/ACTION$getItems",
        "params": {"scopeMap": {"name": "MUSW__Permit2__c", "label": "Permit", "labelPlural": "Permits",
                                "keyPrefix": "a1B", "namespace": "forceCommunity",
                                "id": "forceCommunity:MUSW__Permit2__c", "cacheable": "Y"},
                   "term": term, "pageSize": size, "currentPage": page, "sortBy": None, "enableRowActions": False,
                   "context": {"persistedContextParams": {"feeds": {}}}, "withSpellCorrection": False}}]}
    body = urllib.parse.urlencode({"message": json.dumps(msg), "aura.context": json.dumps(ctx),
                                   "aura.pageURI": "/s/global-search/" + urllib.parse.quote(term),
                                   "aura.token": "null"}).encode()
    for attempt in range(4):
        try:
            req = urllib.request.Request(AURA, data=body, headers={
                "User-Agent": UA, "Content-Type": "application/x-www-form-urlencoded; charset=UTF-8"})
            a = json.loads(urllib.request.urlopen(req, timeout=90).read())["actions"][0]
            if a.get("state") != "SUCCESS":
                raise RuntimeError(a.get("error"))
            return a["returnValue"]
        except Exception:
            if attempt == 3:
                raise
            time.sleep(5 * (attempt + 1))


TMK_RE = re.compile(r"\[(?:TMK|Properties):\s*([^\]]*)\]", re.I)


def _house(h: str) -> str:
    """'91-0174' -> '91-174'; '0123A' -> '123A'; '91-619-C' -> '91-619C' (the same house written two ways)."""
    h = re.sub(r"-?([A-Z])$", r"\1", h.upper().strip())
    return "-".join(re.sub(r"^0+(?=\d)", "", p) for p in h.split("-"))


def parse(rec: dict) -> dict:
    desc = rec.get("MUSW__Description__c") or ""
    m = TMK_RE.search(desc)
    tmks = re.findall(r"\b(\d{8})\b", m[1]) if m else []
    # "[TMK: 91026053][EFR] 91-0174 OLAI ST // ..." -> the address sits between the tags and "//"
    head = re.sub(r"^(\s*(\([^)]*\)|\[[^\]]*\])\s*)+", "", desc.split("//")[0]).strip()
    a = re.match(r"^(\d+(?:-\d+)?(?:-?[A-Z])?)\s+(.+?)\.?$", head.upper())
    return {"permit": rec.get("Name", ""), "id": rec.get("Id", ""), "tmks": tmks,
            "house": _house(a[1]) if a else "", "address": head.upper() if a else "",
            "desc": desc,  # the applicant (often a person) isn't kept
            "type": (rec.get("RecordType") or {}).get("Name", ""), "status": rec.get("MUSW__Status__c") or "",
            "phase": rec.get("MUSW__Phase__c") or "", "created": (rec.get("CreatedDate") or "")[:10],
            "issued": (rec.get("MUSW__Issue_Date__c") or "")[:10]}


def keep(p: dict) -> bool:
    return (p["created"] >= SINCE and bool(p["tmks"])
            and battery_claimed(p["desc"]) and not DEAD.search(p["status"] + " " + p["phase"]))


def prefixes() -> list[str]:
    """Every 4-digit TMK prefix on Oahu, from the parcels in permits.db."""
    import sqlite3
    con = sqlite3.connect(ROOT / "data" / "permits.db")
    try:
        return [r[0] for r in con.execute("SELECT DISTINCT substr(geo_tmk, 1, 4) FROM properties "
                                          "WHERE length(geo_tmk) = 8 ORDER BY 1")]
    finally:
        con.close()


def collect(pres: list[str] | None = None, log=print) -> dict:
    ctx = _context()
    seen: dict[str, dict] = {}
    pres = pres or prefixes()

    def run(prefix: str) -> int:
        page, n = 1, 0
        while True:
            rv = search(ctx, QUERY.format(prefix), page)
            rows = rv.get("result") or []
            for r in rows:
                rec = r.get("record") or {}
                if rec.get("Id"):
                    seen[rec["Id"]] = rec
            n += len(rows)
            time.sleep(PAUSE)
            if not rows or not rv.get("moreResultsAvailable"):
                return n
            page += 1

    for i, pre in enumerate(pres):
        if run(pre) >= CAP:
            for d in "0123456789":
                run(pre + d)
        if i % 25 == 0:
            log(f"{i + 1}/{len(pres)} TMK areas, {len(seen)} permits found")
    permits = sorted(({k: v for k, v in p.items() if k not in ("id", "phase")} | {"desc": p["desc"][:300]}
                      for p in map(parse, seen.values()) if keep(p)), key=lambda p: p["created"])
    data = {"pulled": time.strftime("%Y-%m-%d %H:%M"), "searched": len(seen), "permits": permits}
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(data, separators=(",", ":")))
    return data


# --- reading it back ---------------------------------------------------------------------------------------------
def load() -> dict:
    if OUT.exists():
        return json.loads(OUT.read_text())
    if SHIPPED.exists():
        import gzip
        return json.loads(gzip.decompress(SHIPPED.read_bytes()))
    return {"pulled": "", "permits": []}


def index(data: dict | None = None) -> dict[tuple[str, str], list[dict]]:
    """{(tmk, house): [permits]} for matching homes."""
    out: dict[tuple[str, str], list[dict]] = {}
    for p in (data or load())["permits"]:
        for t in p["tmks"]:
            out.setdefault((t, p["house"]), []).append(p)
    return out


def match(idx: dict, tmk: str, house: str, only_home_on_lot: bool = False) -> list[dict]:
    """Battery permits for this home: same TMK *and* same house number. A permit naming no house number counts
    only when this is the lot's one home (so it can't be another house's permit)."""
    if not tmk or not house:
        return []
    return idx.get((tmk, _house(house)), []) + (idx.get((tmk, ""), []) if only_home_on_lot else [])


if __name__ == "__main__":
    d = collect()
    print(f"{len(d['permits'])} battery permits since {SINCE} (from {d['searched']} search hits)")
