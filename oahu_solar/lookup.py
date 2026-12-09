"""Bulk address lookup against permits.db (local only — no network).

Matching hierarchy (spec §5):
 1. Exact match       – the submitted text equals an address string recorded on a permit
 2. Normalized match  – same normalized house number + street (+ compatible unit), or a TMK
 3. Possible match    – verified aliases (unit/letter-suffix forms, TMK-conflict variants)
 4. Possible match    – fuzzy street name with the *same* house number (suggestion only)
 Ambiguous match      – several properties fit; the user must choose
 Address not found

A permit is never assigned from a different house number automatically.
"""
from __future__ import annotations

import builtins
import json
import sqlite3
from dataclasses import dataclass, field
from datetime import date

from rapidfuzz import fuzz, process

from . import config as C
from .normalize import SUFFIXES
from .normalize import (ParsedAddress, exact_form, looks_like_tmk, make_key, normalize_tmk,
                        parse_address)

SUFFIX_VALUES = set(SUFFIXES.values())

PROPERTY_FIELDS = (
    "property_key, display_address, house, street, unit, base_key, zip, city, tmks, n_permits, "
    "n_solar_permits, n_battery_permits, solar_status, battery_status, classification, "
    "first_solar_date, latest_solar_date, first_battery_date, latest_battery_date, solar_contractor, "
    "solar_permit_status, battery_permit_status, has_pv_removal, has_battery_removal, has_pv_expansion, "
    "combined_install, review_flags, lat, lon, geo_status, geo_confidence, geo_source, geo_tmk")


@dataclass
class LookupResult:
    position: int
    input_address: str
    normalized_input: str = ""
    match_confidence: str = C.MATCH_NOT_FOUND
    match_note: str = ""
    property: dict | None = None
    candidates: list = field(default_factory=list)   # property dicts for possible/ambiguous
    duplicate_of: int | None = None                  # position of first identical submission

    @builtins.property
    def property_key(self) -> str | None:
        return self.property["property_key"] if self.property else None


def property_uid(property_key: str) -> str:
    """Stable identifier that survives permit-database rebuilds (derived from the normalized address)."""
    return "oahu:" + property_key


def unmatched_uid(text: str) -> str:
    p = parse_address(text)
    return "unmatched:" + (p.key or exact_form(text))


def _row(r: sqlite3.Row | None) -> dict | None:
    if r is None:
        return None
    d = dict(r)
    try:
        d["review_flags"] = json.loads(d.get("review_flags") or "[]")
    except (TypeError, ValueError):
        d["review_flags"] = []
    return d


class Matcher:
    def __init__(self, con: sqlite3.Connection):
        self.con = con
        self._house_cache: dict[str, list] = {}

    # -- primitive queries
    def props_by_keys(self, keys) -> dict[str, dict]:
        keys = [k for k in dict.fromkeys(keys) if k]
        out = {}
        for i in range(0, len(keys), 500):
            chunk = keys[i:i + 500]
            q = f"SELECT {PROPERTY_FIELDS} FROM properties WHERE property_key IN ({','.join('?' * len(chunk))})"
            for r in self.con.execute(q, chunk):
                out[r["property_key"]] = _row(r)
        return out

    def get_property(self, key: str) -> dict | None:
        return self.props_by_keys([key]).get(key)

    def _by_base(self, base_key: str) -> list[dict]:
        return [_row(r) for r in self.con.execute(
            f"SELECT {PROPERTY_FIELDS} FROM properties WHERE base_key = ? ORDER BY unit", (base_key,))]

    def _alias(self, alias: str, kind: str) -> list[str]:
        return [r[0] for r in self.con.execute(
            "SELECT property_key FROM address_aliases WHERE alias = ? AND kind = ?", (alias, kind))]

    def _streets_for_house(self, house: str) -> list[str]:
        if house not in self._house_cache:
            self._house_cache[house] = [r[0] for r in self.con.execute(
                "SELECT DISTINCT street FROM properties WHERE house = ?", (house,))]
        return self._house_cache[house]

    # -- single address
    def match_one(self, text: str, position: int = 0) -> LookupResult:
        res = LookupResult(position=position, input_address=text)
        raw = (text or "").strip()
        if not raw:
            res.match_note = "blank line"
            return res

        # TMK search
        if looks_like_tmk(raw) and not parse_address(raw).valid:
            tmks = normalize_tmk(raw.upper().replace("TMK", ""))
            res.normalized_input = "TMK " + ",".join(tmks)
            keys = [r[0] for r in self.con.execute(
                f"SELECT property_key FROM property_tmks WHERE tmk IN ({','.join('?' * len(tmks))})", tmks)] if tmks else []
            props = list(self.props_by_keys(keys).values())
            if len(props) == 1:
                res.match_confidence, res.property = C.MATCH_NORMALIZED, props[0]
                res.match_note = "matched by TMK"
            elif props:
                res.match_confidence, res.candidates = C.MATCH_AMBIGUOUS, props
                res.match_note = f"TMK is shared by {len(props)} recorded addresses — select one"
            else:
                res.match_note = "TMK not found in permit records"
            return res

        p: ParsedAddress = parse_address(raw)
        res.normalized_input = p.display if p.valid else exact_form(raw)

        # 1. exact text
        ex = self._alias(exact_form(raw), "exact")
        if len(ex) == 1:
            prop = self.get_property(ex[0])
            if prop:
                res.match_confidence, res.property = C.MATCH_EXACT, prop
                self._unit_note(res, p)
                return res
        if not p.valid:
            res.match_note = "could not parse a house number and street"
            return res

        # 2. normalized
        prop = self.get_property(p.key)
        if prop:
            res.match_confidence, res.property = C.MATCH_NORMALIZED, prop
            self._unit_note(res, p)
            return res
        # 2b. trailing token was a street word, not a city ("123 ALA KAILUA")
        for alt in p.alternates:
            if alt[1] != p.street and alt[0] == p.house and alt[2] == p.unit:
                prop = self.get_property(make_key(*alt))
                if prop:
                    res.match_confidence, res.property = C.MATCH_NORMALIZED, prop
                    return res

        siblings = self._by_base(p.base_key)
        if p.unit:
            no_unit = [s for s in siblings if not s["unit"]]
            if no_unit:
                res.match_confidence, res.candidates = C.MATCH_POSSIBLE, no_unit
                res.match_note = (f"no permits recorded for unit {p.unit}; building/lot-level records exist "
                                  f"at {no_unit[0]['display_address']}")
                return res
        elif siblings:
            if len(siblings) == 1:
                res.match_confidence, res.candidates = C.MATCH_POSSIBLE, siblings
                res.match_note = f"only a unit-level record exists ({siblings[0]['display_address']})"
            else:
                res.match_confidence, res.candidates = C.MATCH_AMBIGUOUS, siblings
                res.match_note = f"{len(siblings)} separate units recorded at this address — select one"
            return res

        # 3. verified aliases: unit/letter-suffix and leading-zero forms, TMK-conflict variants
        alt_props = []
        for alt in p.alternates:
            if alt[1] == p.street:
                pr = self.get_property(make_key(*alt))
                if pr:
                    alt_props.append(pr)
        conflict = self.props_by_keys(self._alias(p.key, "tmk_conflict_variant")).values()
        alt_props += [c for c in conflict if c["property_key"] not in {a["property_key"] for a in alt_props}]
        if alt_props:
            res.match_confidence = C.MATCH_POSSIBLE if len(alt_props) == 1 else C.MATCH_AMBIGUOUS
            res.candidates = alt_props
            res.match_note = "alternate recorded form of this address (unit / letter suffix / permit address variant) — confirm"
            return res

        # 4. fuzzy street, same house number only
        streets = self._streets_for_house(p.house)
        # missing street suffix ("91-1103 HUALEWA" -> "91-1103 HUALEWA PL") when unique
        if p.street.split(" ")[-1] not in SUFFIX_VALUES:
            full = [s for s in streets if s.rsplit(" ", 1)[0] == p.street and s.rsplit(" ", 1)[-1] in SUFFIX_VALUES]
            if len(full) == 1:
                prop = self.get_property(make_key(p.house, full[0], p.unit))
                if prop:
                    res.match_confidence, res.property = C.MATCH_NORMALIZED, prop
                    res.match_note = f"street suffix added ({full[0]})"
                    return res
        if streets:
            hits = process.extract(p.street, streets, scorer=fuzz.WRatio, limit=5, score_cutoff=82)
            keys = []
            for street, score, _ in hits:
                keys += [r[0] for r in self.con.execute(
                    "SELECT property_key FROM properties WHERE house = ? AND street = ? ORDER BY unit",
                    (p.house, street))]
            props = list(self.props_by_keys(keys).values())
            if props:
                res.match_confidence = C.MATCH_POSSIBLE if len(props) == 1 else C.MATCH_AMBIGUOUS
                res.candidates = props
                res.match_note = ("street name differs (possible typo): "
                                  + "; ".join(f"{h[0]} ({int(h[1])}%)" for h in hits) + " — confirm")
                return res
        res.match_note = "no permit records at this house number and street"
        return res

    def _unit_note(self, res: LookupResult, p: ParsedAddress):
        prop = res.property
        if not prop or prop["unit"]:
            return
        others = self.con.execute(
            "SELECT COUNT(*) FROM properties WHERE base_key = ? AND unit != ''", (prop["base_key"],)).fetchone()[0]
        if others:
            res.match_note = f"{others} unit-level record(s) at this address are tracked separately"

    # -- bulk
    def match_many(self, addresses: list[str]) -> list[LookupResult]:
        seen: dict[str, int] = {}
        cache: dict[str, LookupResult] = {}
        out = []
        for i, a in enumerate(addresses):
            norm = parse_address(a).key or exact_form(a)
            r = None
            if norm in cache:
                src = cache[norm]
                r = LookupResult(position=i, input_address=a, normalized_input=src.normalized_input,
                                 match_confidence=src.match_confidence, match_note=src.match_note,
                                 property=src.property, candidates=src.candidates,
                                 duplicate_of=seen[norm])
                if r.match_confidence == C.MATCH_EXACT and exact_form(a) != exact_form(addresses[seen[norm]]):
                    r.match_confidence = C.MATCH_NORMALIZED
            else:
                r = self.match_one(a, i)
                cache[norm] = r
                seen[norm] = i
            out.append(r)
        return out

    # -- details
    def permits_for(self, property_key: str) -> list[dict]:
        q = """
        SELECT p.objectid, p.permit_no, p.app_no, p.permit_date, p.issuedate, p.createddate, p.completeddate,
               p.statusdescription, p.status_category, p.proposeduse, p.otherwork, p.permit_type,
               p.structurecode, p.occupancy, p.commercialresidential, p.pv_flag, p.solar_flag,
               p.contractor_name, p.tmk_raw, p.address_raw, p.joblocation_raw, p.estimated_value,
               c.pv_install, c.pv_removal, c.pv_reinstall, c.pv_expansion, c.battery_install,
               c.battery_removal, c.battery_excluded, c.solar_thermal, c.rules, c.keywords, c.reason,
               pp.link_source, pp.tmk_check, pp.shared_link
        FROM property_permits pp JOIN permits p USING(objectid) JOIN permit_class c USING(objectid)
        WHERE pp.property_key = ? ORDER BY p.permit_date DESC"""
        return [dict(r) for r in self.con.execute(q, (property_key,))]


def solar_age_years(first_solar_date: str | None, today: date | None = None) -> int | None:
    if not first_solar_date:
        return None
    today = today or date.today()
    y, m, d = map(int, first_solar_date[:10].split("-"))
    age = today.year - y - ((today.month, today.day) < (m, d))
    return max(age, 0)


def age_bucket(age: int | None) -> str:
    if age is None:
        return "Installation year unknown"
    if age >= 10:
        return "10+ years old"
    if age >= 5:
        return "5–9 years old"
    return "Less than 5 years old"


def permit_tags(p: dict) -> str:
    tags = []
    if p["pv_install"]:
        tags.append("PV")
    if p["pv_reinstall"]:
        tags.append("PV remove & reinstall")
    if p["pv_expansion"]:
        tags.append("PV expansion")
    if p["pv_removal"]:
        tags.append("PV REMOVAL")
    if p["battery_install"]:
        tags.append("Battery")
    if p["battery_removal"]:
        tags.append("BATTERY REMOVAL")
    if p["battery_excluded"]:
        tags.append("battery mention excluded")
    if p["solar_thermal"]:
        tags.append("solar water heater / non-PV solar")
    return ", ".join(tags) or "not solar/battery"
