"""Oahu address normalization.

Produces a deterministic key ``HOUSE|STREET|UNIT`` used to join user input to permit
records. Hawaii hyphenated house numbers ("91-123") are preserved; the hyphen is never
removed.  Letter suffixes are canonicalised ("335B" / "335 B" / "335-B" -> "335-B").
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field

# Oahu postal communities / DPP area names seen in the dataset, longest first.
CITY_NAMES = sorted({
    "HONOLULU", "EWA BEACH", "EWA", "KAPOLEI", "WAIPAHU", "MILILANI", "MILILANI TOWN",
    "AIEA", "PEARL CITY", "WAHIAWA", "HALEIWA", "WAIALUA", "KAILUA", "KANEOHE", "WAIMANALO",
    "HAUULA", "LAIE", "KAHUKU", "KAAAWA", "KUNIA", "WAIANAE", "NANAKULI", "MAILI", "MAKAHA",
    "KALAELOA", "WAIKIKI", "BARBERS POINT", "BARBERS POINT N A S", "HAWAII KAI", "KAHALA",
    "MANOA", "KAIMUKI", "KANEOHE MCBH", "MCBH KANEOHE BAY", "KANEOHE BAY", "SCHOFIELD BARRACKS",
    "WHEELER ARMY AIRFIELD", "FORT SHAFTER", "CAMP H M SMITH", "PEARL HARBOR", "HICKAM",
    "JBPHH", "WAIALAE KAHALA", "MAKIKI", "DOWNTOWN", "KAPALAMA", "TRIPLER", "HALSEY TER",
    "PUNALUU", "SUNSET BEACH", "KANEOHE MARINE CORPS BASE", "OCEAN POINT", "EWA GENTRY",
    # neighbourhood / DPP area names people put in the city slot
    "MAKAKILO", "HONOKAI HALE", "ROYAL KUNIA", "WAIKELE", "KO OLINA", "WAIPIO", "NUUANU",
    "MOANALUA", "SALT LAKE", "KALIHI", "PALOLO", "KAPAHULU", "AINA HAINA", "NIU VALLEY",
    "MAKAKILO CITY", "ENCHANTED LAKES", "LANIKAI", "MILILANI MAUKA", "KAHALUU", "WAIAHOLE",
}, key=len, reverse=True)

STATE_TOKENS = {"HI", "HAWAII", "HAWAI I", "USA", "US"}

# Street-type suffixes -> abbreviation used in the Honolulu permit data.
SUFFIXES = {
    "STREET": "ST", "STR": "ST", "ST": "ST",
    "AVENUE": "AVE", "AV": "AVE", "AVE": "AVE",
    "PLACE": "PL", "PL": "PL",
    "DRIVE": "DR", "DR": "DR", "DRV": "DR",
    "ROAD": "RD", "RD": "RD",
    "HIGHWAY": "HWY", "HWY": "HWY", "HWAY": "HWY",
    "LOOP": "LP", "LP": "LP",
    "WAY": "WAY", "WY": "WAY",
    "BOULEVARD": "BLVD", "BLVD": "BLVD", "BL": "BLVD",
    "CIRCLE": "CIR", "CIR": "CIR", "CIRC": "CIR",
    "LANE": "LN", "LN": "LN",
    "PARKWAY": "PKWY", "PKWY": "PKWY", "PKY": "PKWY",
    "COURT": "CT", "CT": "CT",
    "TERRACE": "TER", "TER": "TER", "TERR": "TER",
    "SQUARE": "SQ", "SQ": "SQ",
    "RISE": "RISE", "ROW": "ROW", "WALK": "WALK", "MALL": "MALL",
    "TRAIL": "TRL", "TRL": "TRL",
}
# Whole-token replacements applied anywhere in the street name.
STREET_TOKEN_ALIASES = {
    "HEIGHTS": "HTS", "MOUNT": "MT", "FORT": "FT",
    "NORTH": "N", "SOUTH": "S", "EAST": "E", "WEST": "W",
}
# Whole-street aliases (dataset spelling on the right).
STREET_ALIASES = {
    "KAMEHAMEHA HWY": "KAM HWY",
    "KAMEHAMEHA IV RD": "KAM IV RD",
}

UNIT_WORDS = r"(?:UNIT|APT|APARTMENT|AP|STE|SUITE|RM|ROOM|SPC|SPACE|NO|#)"
_UNIT_RE = re.compile(rf"(?:\s|^)(?:{UNIT_WORDS}\.?\s*#?\s*|#\s*)((?:FL\s*)?[A-Z0-9][A-Z0-9\-/]*)\s*$")
_SUFFIX_WORDS = "|".join(sorted(set(SUFFIXES) - {"ROW", "WALK", "MALL", "RISE", "SQ", "SQUARE"}, key=len, reverse=True))
_SUFFIX_UNIT_RE = re.compile(rf"\s(?:{_SUFFIX_WORDS})(\s*-\s*|\s+)([0-9]+[A-Z]?|[A-Z]|[A-Z]{{1,2}}-?[0-9]+|[A-Z0-9]{{1,3}}/[A-Z0-9]{{1,4}})$")
_BLDG_RE = re.compile(r"\s(?:BLDG|BUILDING)\s*#?\s*([A-Z0-9\-]+)\b")
# Free-text clerks append to job locations; everything from these markers on is not address.
_NOISE_TAIL_RES = [
    re.compile(r"\s+-*\s*\bLOTS?\b.*$"),                       # "- LOT #60", "-- LOTS 8291, 8025"
    re.compile(r"\s+-*\s*\bMODEL\b.*$"),                       # "- MODEL S-9 A W/ OPTIONS"
    re.compile(r"\s+-+\s*(?:NEW\s+)?(?:CARPORT|GARAGE)\b.*$"),  # "- NEW CARPORT"
    re.compile(r"\s*\bSEE\s+NOTES?\b.*$"),
    re.compile(r"\s*\*{2,}.*$"),
]
_DASH_TAIL_RE = re.compile(
    rf"^(.*?\s(?:{_SUFFIX_WORDS})\b.*?)\s+-+\s+(?!(?:BLDG|BUILDING|UNIT|APT|STE|SUITE|NO|#)\b)(?![A-Z]$|[A-Z]{{0,2}}-?\d+[A-Z]?$)\S.*$")
_TAIL_KEEP_RE = re.compile(rf"^(?:{UNIT_WORDS}|BLDG|BUILDING|FL|FLR|FLOOR|N|S|E|W|EXT|EXTENSION)\b")


def _trim_note_after_street(line: str) -> str:
    """Drop a clerk's note (3+ words) that follows the street-type word. The street-type word must
    not be the first street word, so names like "ST LOUIS DR" are left alone."""
    toks = line.split(" ")
    for i in range(2, len(toks) - 3):
        if toks[i] in SUFFIXES:
            tail = " ".join(toks[i + 1:]).lstrip(" -")
            if (_TAIL_KEEP_RE.match(tail) or re.search(r"\b(?:BLDG|BUILDING|UNIT|APT)\b", tail)
                    or any(tail.startswith(c + " ") or tail == c for c in CITY_NAMES)):
                return line
            return " ".join(toks[: i + 1])
    return line


_MULTI_UNIT_RE = re.compile(r"\b(UNITS?|APTS?)\s*#?\s*([A-Z0-9\-]+)\s*(?:&|\+|AND|,)?\s+[A-Z0-9\-]{1,4}$")
_FLOOR_RE = re.compile(r"\s(?:FL|FLR|FLOOR)\s*([0-9]+)\s*$")
_HOUSE_RE = re.compile(r"^(\d{1,3}-\d{1,5}|\d{1,6})(?:-?([A-Z])(?=\s)|\s([A-DF-MO-RT-VX-Z])(?=\s)|-([A-Z]\d?)|-(\d{1,2})(?=\s))?\s+(.*)$")
_ZIP_RE = re.compile(r"\b(96[78]\d{2})(?:-\d{4})?\s*$")
_OKINA = dict.fromkeys(map(ord, "ʻ‘’ʼ'`´"), None)


@dataclass(frozen=True)
class ParsedAddress:
    raw: str
    house: str = ""
    street: str = ""
    unit: str = ""
    zip: str = ""
    city: str = ""
    alternates: tuple = field(default_factory=tuple)  # other plausible (house, street, unit) parses

    @property
    def valid(self) -> bool:
        return bool(self.house and self.street)

    @property
    def key(self) -> str:
        return make_key(self.house, self.street, self.unit) if self.valid else ""

    @property
    def base_key(self) -> str:
        return make_key(self.house, self.street, "") if self.valid else ""

    @property
    def display(self) -> str:
        if not self.valid:
            return self.raw.strip()
        s = f"{self.house} {self.street}"
        return f"{s} UNIT {self.unit}" if self.unit else s

    @property
    def hyphen_prefix(self) -> str:
        """'91' for '91-1234', '' for non-hyphenated Honolulu-style numbers."""
        return self.house.split("-")[0] if re.match(r"^\d{1,3}-\d", self.house) else ""


def make_key(house: str, street: str, unit: str = "") -> str:
    return f"{house}|{street}|{unit}"


def clean_text(s: str) -> str:
    """Uppercase, strip diacritics/okina, unify dashes and whitespace."""
    if s is None:
        return ""
    s = unicodedata.normalize("NFKC", str(s))
    s = s.translate(_OKINA)
    s = "".join(c for c in unicodedata.normalize("NFKD", s) if not unicodedata.combining(c))
    s = s.upper()
    s = re.sub(r"[‐-―−]", "-", s)       # unicode dashes -> hyphen
    s = re.sub(r"[\r\n\t]+", " ", s)
    s = re.sub(r"\s+", " ", s).strip()
    return s


def exact_form(s: str) -> str:
    """Minimal normalisation used for the 'Exact match' tier: case/whitespace/trailing punctuation only."""
    s = re.sub(r"\s+", " ", str(s or "")).strip().upper()
    return s.rstrip(" .,;")


def normalize_house(h: str) -> str:
    h = h.strip().upper().replace(" ", "")
    m = re.match(r"^(\d{1,3}-\d{1,5}|\d{1,6})-?([A-Z]\d?|\d{1,2})?$", h)
    if not m:
        return h
    base, suf = m.group(1), m.group(2)
    if "-" in base:  # "41-037" == "41-37": drop leading zeros after the hyphen (hyphen kept)
        a, b = base.split("-")
        base = f"{a}-{int(b)}"
    return f"{base}-{suf}" if suf else base


def normalize_street(street: str) -> str:
    street = re.sub(r"[^A-Z0-9 \-/]", " ", street)
    street = re.sub(r"\s+", " ", street).strip()
    toks = street.split(" ")
    toks = [STREET_TOKEN_ALIASES.get(t, t) for t in toks]
    if toks and toks[-1] in SUFFIXES and len(toks) > 1:
        toks[-1] = SUFFIXES[toks[-1]]
    street = " ".join(toks)
    return STREET_ALIASES.get(street, street)


def normalize_unit(u: str) -> str:
    u = re.sub(r"[^A-Z0-9\- ]", "", u.upper()).strip()
    u = re.sub(rf"^{UNIT_WORDS}\s*", "", u).strip()
    u = u.lstrip("0") or u
    return u.replace(" ", "")


def _strip_city_state_zip(s: str) -> tuple[str, str, str, bool]:
    """Returns (rest, zip, city, city_was_ambiguous)."""
    zip_code = ""
    m = _ZIP_RE.search(s)
    if m:
        zip_code = m.group(1)
        s = s[: m.start()].strip(" ,")
    # state
    changed = True
    while changed:
        changed = False
        for st in STATE_TOKENS:
            if s.endswith(" " + st) or s.endswith("," + st):
                s = s[: -len(st)].strip(" ,")
                changed = True
    city = ""
    # DPP style "Honolulu / Makiki"
    if "/" in s:
        idx = [i for i, ch in enumerate(s) if ch == "/"]
        for i in reversed(idx):            # "Honolulu / Makiki", "Makakilo/Kapolei/Honokai Hale"
            left = s[:i].strip()
            for c in CITY_NAMES:
                if left.endswith(" " + c):
                    return left[: -len(c)].strip(" ,"), zip_code, c, False
    for c in CITY_NAMES:
        if s.endswith(" " + c) and len(s) > len(c) + 3:
            city = c
            s = s[: -len(c)].strip(" ,")
            break
    return s, zip_code, city, bool(city)


def parse_address(raw: str) -> ParsedAddress:
    """Parse a free-form Oahu address into (house, street, unit)."""
    if raw is None:
        return ParsedAddress(raw="")
    first = next((ln for ln in str(raw).splitlines() if ln.strip()), "")  # notes follow on later lines
    text = clean_text(first)
    text = re.sub(r"^(\d{1,3})\s*-\s*(\d)", r"\1-\2", text)  # "91 - 123" -> "91-123"
    text = re.sub(r"\([^)]*\)?", " ", text)                   # "(Rear Right Unit)"
    text = re.sub(r"^(\d{1,3}-\d{1,5}|\d{1,6})\s+\1(?=[\s/-])", r"\1", text)     # "51-302 51-302/A KEKIO RD"
    text = re.sub(r"^(\d{1,3}-\d{1,5}|\d{1,6})\s*[-/]\s*([A-Z])(?=\s)", r"\1-\2", text)  # "1106 - A", "46-257/A"
    text = re.sub(r"\s+", " ", text).strip()
    if not text:
        return ParsedAddress(raw=str(raw))

    unit = ""
    city = ""
    zip_code = ""
    # Comma-separated parts: first is the street line, others unit / city / state / zip.
    parts = [p.strip() for p in text.split(",") if p.strip()]
    line = parts[0] if parts else text
    for p in parts[1:]:
        pu = re.match(rf"^(?:{UNIT_WORDS}\.?\s*#?\s*|#\s*)([A-Z0-9][A-Z0-9\-/]*)$", p)
        if pu and not unit:
            unit = normalize_unit(pu.group(1))
            continue
        zm = _ZIP_RE.search(p)
        if zm:
            zip_code = zm.group(1)
        pc = re.sub(r"\b(HI|HAWAII)\b", "", _ZIP_RE.sub("", p)).strip(" ,")
        pc = re.sub(r"\s*/.*$", "", pc).strip()
        if pc in CITY_NAMES:
            city = pc

    line = re.sub(r"[\"']", "", line.replace(".", " ").replace("&", " & "))
    # "3820 & 3820/A NOEAU ST": a permit for a house and its letter-suffix sibling keys to the first house
    line = re.sub(r"^(\d{1,3}-\d{1,5}|\d{1,6})\s*(?:&|AND|,)\s*\1\s*[-/]?\s*[A-Z]\b", r"\1", line)
    line = re.sub(r"\s+", " ", line).strip()
    # unit written before the street: "44-121 #1 LAHA STREET" -> "44-121 LAHA STREET UNIT 1"
    line = re.sub(r"^(\d{1,3}-\d{1,5}(?:-[A-Z])?|\d{1,6}(?:-[A-Z])?)\s+(?:#|UNIT|APT)\s*([A-Z0-9][A-Z0-9-]*)\s+([A-Z].*)$",
                  r"\1 \3 UNIT \2", line)
    for rx in _NOISE_TAIL_RES:
        line = rx.sub("", line).strip(" -")
    line = _MULTI_UNIT_RE.sub(r"UNIT \2", line)
    line = re.sub(r"\b(BLDG|BUILDING)\s*#\s*", r"\1 ", line)    # "Bldg #12" is a building, not a unit
    line = _DASH_TAIL_RE.sub(r"\1", line)                   # "AUAHI ST - KOULA SITEWORK"
    line, z2, c2, city_guessed = _strip_city_state_zip(line)
    zip_code = zip_code or z2
    city = city or c2
    line = re.sub(r"\s+/+(?:\s.*)?$", "", line).strip()      # "PEKAU STREET / SALES", "UNIT 36 //"
    line = _MULTI_UNIT_RE.sub(r"UNIT \2", line)            # again, now that city/ZIP are gone
    line = _trim_note_after_street(line)                   # "MOKUOLA STREET DONNA M TO SUBMIT TAX SET"

    line = re.sub(r"\s+-*\s*LOT\s+[A-Z0-9\-]+.*$", "", line).strip()   # "-- LOT E134 (5854 SF)"
    # unit glued to the street suffix ("ALA KIMO DR-6B") or trailing after it ("NOLA ST 15C")
    sm = _SUFFIX_UNIT_RE.search(line)
    if sm and not unit:
        unit = normalize_unit(sm.group(2))
        line = line[: sm.start(2)].rstrip(" -")
    # Unit at end of street line
    m = _UNIT_RE.search(line)
    if m and not unit:
        unit = normalize_unit(m.group(1))
        line = line[: m.start()].strip()
    bm = _BLDG_RE.search(line)
    if bm:
        bld = "BLDG" + bm.group(1)
        unit = f"{bld}-{unit}" if unit else bld
        line = re.sub(r"\s+", " ", line[: bm.start()] + " " + line[bm.end():]).strip(" -")
        line = re.sub(r"\s+-+\s+", " ", line)
    fm = _FLOOR_RE.search(line)
    if fm:
        line = line[: fm.start()].strip()
    if bm or m:  # a city may precede the unit/building ("1020 AE ST KAPOLEI BLDG J")
        line, z3, c3, g3 = _strip_city_state_zip(line)
        zip_code, city = zip_code or z3, city or c3
        city_guessed = city_guessed or g3

    hm = _HOUSE_RE.match(line)
    if not hm:
        return ParsedAddress(raw=str(raw), zip=zip_code, city=city)
    house_base = hm.group(1)
    suffix = hm.group(2) or hm.group(3) or hm.group(4) or hm.group(5) or ""
    street_raw = hm.group(6)
    house = normalize_house(f"{house_base}-{suffix}" if suffix else house_base)
    street = normalize_street(street_raw)
    if not street or not re.search(r"[A-Z]", street):
        return ParsedAddress(raw=str(raw), zip=zip_code, city=city)

    alternates = []
    if city_guessed:
        # The trailing city might actually be part of the street name (e.g. "ALA KAILUA").
        alt_street = normalize_street(f"{street_raw} {city}")
        alternates.append((house, alt_street, unit))
    if suffix and re.fullmatch(r"[A-Z]", suffix) and not unit:
        # "335-B ONEAWA ST" may be recorded as "335 ONEAWA ST UNIT B"
        alternates.append((normalize_house(house_base), street, suffix))
    if unit and not suffix and re.fullmatch(r"[A-Z]", unit):
        # "335 ONEAWA ST UNIT B" may be recorded as "335-B ONEAWA ST"
        alternates.append((f"{house_base}-{unit}", street, ""))
    return ParsedAddress(raw=str(raw), house=house, street=street, unit=unit, zip=zip_code,
                         city=city, alternates=tuple(alternates))


def normalize_tmk(raw: str) -> list[str]:
    """Extract 8-digit Oahu TMKs (zone/section/plat/parcel) from a TMK field or user input.

    Accepts '91038107', '9-1-038:107', '(1) 9-1-038-107', '1-9-1-038-107-0000'.
    Values starting with '*' in the permit data are internal ids, not TMKs, and are ignored.
    """
    out = []
    if not raw:
        return out
    for piece in re.split(r"[,;]", str(raw)):
        p = piece.strip()
        if not p or p.startswith("*"):
            continue
        p = re.sub(r"^\(?1\)?\s*[-\s]\s*(?=\d-\d)", "", p)  # island code "(1) "
        digits = re.sub(r"\D", "", p)
        m = re.match(r"^\s*(\d)\s*[-:\s]\s*(\d)\s*[-:\s]\s*(\d{1,3})\s*[-:\s]\s*(\d{1,3})", p)
        if m:
            out.append(f"{m.group(1)}{m.group(2)}{int(m.group(3)):03d}{int(m.group(4)):03d}")
        elif len(digits) == 8:
            out.append(digits)
        elif len(digits) == 9 and digits.startswith("1"):
            out.append(digits[1:])
        elif len(digits) == 12 and digits.startswith("1"):  # with CPR
            out.append(digits[1:9])
    return list(dict.fromkeys(out))


def looks_like_tmk(s: str) -> bool:
    s = clean_text(s)
    if s.startswith("TMK"):
        return True
    return bool(re.fullmatch(r"\(?1?\)?\s*\d[-\s:]\d[-\s:]\d{3}[-\s:]\d{3}(?:[-\s:]\d{4})?|\d{8,9}", s))


def tmk_consistent(parsed: ParsedAddress, tmk: str) -> bool | None:
    """Oahu addressing convention check.

    Outside Honolulu's urban zones (1-3) addresses carry a hyphenated prefix equal to the
    TMK zone+section ('91-1234' -> TMK 9-1-...). Returns None when it cannot be decided.
    """
    if not parsed.valid or not tmk or len(tmk) != 8:
        return None
    pref = parsed.hyphen_prefix
    zone = tmk[0]
    if pref:
        # Prefix normally equals zone+section, but neighbouring sections share prefixes
        # (e.g. 92-xxx Kapolei lies in TMK 9-1).  Only a different *zone* is a contradiction.
        if pref == tmk[:2]:
            return True
        return None if pref[0] == zone else False
    if zone in "123":
        return True
    # Plain numbers also occur outside the urban zones (e.g. Kailua, Kapolei): undecidable.
    return None


def format_tmk(tmk: str) -> str:
    if not tmk or len(tmk) != 8:
        return tmk or ""
    return f"{tmk[0]}-{tmk[1]}-{tmk[2:5]}:{tmk[5:8]}"
