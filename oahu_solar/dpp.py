"""On-demand lookup of a property's permit list on the City's DPP website (dppweb.honolulu.gov).

The open-data CSV leaves the permit *description* blank for many online permits (e.g. "New Solar
Photovoltaic Installation with Battery Storage"), so the app can fetch the descriptions DPP shows for
one parcel when you click a button. It uses the parcel's TMK, so you never type split house numbers.
One parcel = 3 small requests; nothing is fetched automatically or in bulk.
"""
from __future__ import annotations

import html as _html
import http.cookiejar
import re
import socket
import threading
import time
import urllib.parse
import urllib.request
from dataclasses import dataclass

BASE = "https://dppweb.honolulu.gov/DPPWeb/"
SEARCH_URL = BASE + "default.aspx?PossePresentation=PropertySearch"
UA = "Mozilla/5.0 (OahuSolarLookup local tool)"
TIMEOUT = 20

BATTERY_RE = re.compile(r"(BATTERY\s+(?:ENERGY\s+)?STORAGE(?:\s+SYSTEM)?|BATTER(?:Y|IES)|ENERGY\s+STORAGE|POWER\s?WALL|"
                        r"\bESS\b|STORAGE\s+SYSTEM|ENCHARGE|LG\s+CHEM|\bRESU\b)", re.I)
def battery_claimed(text: str) -> bool:
    """The text says a battery is (being) installed — not "there will be no battery storage equipment",
    "battery-ready", or a telecom/alarm battery (the same exclusions as the open-data classifier)."""
    from .classify import BATTERY_NEGATION, BATTERY_UNRELATED
    t = text.upper()
    return bool(BATTERY_RE.search(t)) and not BATTERY_NEGATION.search(t) and not BATTERY_UNRELATED.search(t)


PV_RE = re.compile(r"(PHOTO\s?VOLTAIC|\bPV\b|SOLAR\s+(?:PANEL|MODULE|ELECTRIC|ENERGY\s+SYSTEM)|\bMODULES?\b)", re.I)


_PANELS_RE = re.compile(r"PV MODULE COUNT:\s*(\d{1,3})|MODULES?\s*;?\s*COUNT:\s*(\d{1,3})|\((\d{1,3})\)\s*(?:NEW\s+)?(?:PV\s+|SOLAR\s+)?(?:MODULES?|PANELS?)"
                        r"|\b(\d{1,3})\s*(?:NEW\s+)?(?:PV\s+|SOLAR\s+)?(?:MODULES?|PANELS?)\b"
                        r"|\((\d{1,3})\)\s*MODULE", re.I)


def panel_count(desc: str) -> int | None:
    """Number of PV modules a permit description states, if any ("PV MODULE COUNT: 20", "(18) MODULE",
    "22 panel")."""
    for m in _PANELS_RE.finditer(desc or ""):
        n = int(next(g for g in m.groups() if g))
        if 0 < n < 500:
            return n
    return None


class DPPError(Exception):
    pass


class DPPDown(DPPError):
    """The City's site isn't answering at all."""


DOWN_FOR = 300       # seconds to leave a site that didn't answer alone
UP_FOR = 60          # seconds to trust that it answers before looking again
_state = (False, 0.0)  # (up?, good until)
_state_lock = threading.Lock()


def require_up() -> None:
    """Raise DPPDown within a few seconds when the site doesn't accept connections. A request would hang for
    TIMEOUT on each of the site's two servers, for every address or lot. Run before every request."""
    global _state
    with _state_lock:  # parallel lot checks share one probe
        up, until = _state
        if time.monotonic() >= until:
            up = _answers()
            _state = (up, time.monotonic() + (UP_FOR if up else DOWN_FOR))
    if not up:
        raise DPPDown("the City's site isn't answering")


def _answers() -> bool:
    try:
        ips = {a[4][0] for a in socket.getaddrinfo(urllib.parse.urlsplit(BASE).hostname, 443, type=socket.SOCK_STREAM)}
    except OSError:
        return False
    for ip in sorted(ips):
        try:
            socket.create_connection((ip, 443), timeout=3).close()
            return True
        except OSError:
            continue
    return False


@dataclass
class DPPPermit:
    permit_type: str
    application_no: str
    permit_no: str
    description: str
    status: str
    created: str
    issued: str

    @property
    def mentions_battery(self) -> bool:
        return battery_claimed(self.description)

    @property
    def mentions_pv(self) -> bool:
        return bool(PV_RE.search(self.description))


def _opener():
    return urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))


def _get(op, url) -> tuple[str, str]:
    require_up()
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with op.open(req, timeout=TIMEOUT) as r:
        return r.read().decode("utf-8", "replace"), r.geturl()


def _post(op, url, data: dict) -> tuple[str, str]:
    require_up()
    # POSSE expects the datachanges value un-escaped by urlencode's '+' handling: mirror the browser's escape()
    body = "&".join(f"{k}={urllib.parse.quote(str(v), safe='*@-_+./')}" for k, v in data.items()).encode()
    req = urllib.request.Request(url, data=body, headers={
        "User-Agent": UA, "Content-Type": "application/x-www-form-urlencoded", "Referer": url})
    with op.open(req, timeout=TIMEOUT) as r:
        return r.read().decode("utf-8", "replace"), r.geturl()


def _hidden(page: str, name: str) -> str:
    m = re.search(rf'name={name}\s+value="([^"]*)"', page) or re.search(rf'name="{name}"[^>]*value="([^"]*)"', page)
    if not m:
        raise DPPError(f"DPP page layout changed (no {name})")
    return _html.unescape(m.group(1))


def _strip(cell: str) -> str:
    t = re.sub(r"<[^>]+>", " ", cell)
    return re.sub(r"\s+", " ", _html.unescape(t)).strip()


def parse_permit_table(page: str) -> list[DPPPermit]:
    i = page.find("Permit Type")
    if i < 0:
        return []
    out = []
    for row in re.findall(r"<tr[^>]*>(.*?)</tr>", page[i:], flags=re.S | re.I):
        cells = [_strip(c) for c in re.findall(r"<td[^>]*>(.*?)</td>", row, flags=re.S | re.I)]
        cells = [c for c in cells]
        # data rows: [edit icon, type, app no, permit no, description, status, created, issued]
        if len(cells) >= 8 and re.search(r"[A-Za-z]{3} \d{1,2}, \d{4}|^$", cells[-1] or "") and cells[1]:
            c = cells[-7:]
            if c[0] in ("Permit Type",):
                continue
            out.append(DPPPermit(*c))
    return out


def _field_ids(page: str) -> tuple[str, dict]:
    ids, pane = {}, None
    for name in ("HouseNumberPrefix", "HouseNumber", "HouseSuffix", "StreetName", "TMK"):
        m = re.search(rf'id="{name}_(\d+)_S0".*?\'S0\',(\d+)', page, flags=re.S)
        if not m:
            raise DPPError("DPP search form layout changed")
        pane, ids[name] = m.group(1), m.group(2)
    return pane, ids


def _search(op, values: dict) -> tuple[str, str, list[tuple[str, str]]]:
    """Run DPP's property search. Returns (page, url, [(object_id, label)]) -- the list is filled when
    DPP shows several matching parcels instead of opening one."""
    page, _ = _get(op, SEARCH_URL)
    pane, ids = _field_ids(page)
    fn = re.search(r"PerformSearch_fn\(\)\s*\{.*?PosseSubmitLink\([^,]+,\s*(\d+),\s*(\d+)", page, flags=re.S)
    funcdef, target_pane = (fn.group(1), fn.group(2)) if fn else ("5", str(int(pane) - 1))
    changes = ",".join(f"('C','S0',{ids[k]},'{str(v).replace(chr(39), '')}')" for k, v in values.items() if v)
    page, url = _post(op, SEARCH_URL, {
        "currentpaneid": pane, "paneid": target_pane, "functiondef": funcdef, "sortcolumns": "{}",
        "datachanges": f"{_hidden(page, 'datachanges')},{changes},('F','',0,0)", "comesfrom": "posse",
        "changesxml": ""})
    if "PosseObjectId=" in url:
        return page, url, []
    hits = []
    for row in re.findall(r"<tr class=\"possegrid\">(.*?)</tr>", page, flags=re.S):
        m = re.search(r"PosseObjectId=(\d+)", row)
        if m:
            hits.append((m.group(1), _strip(row)))
    # current parcels first; DPP also lists retired ("NOT CURRENT") TMKs
    hits.sort(key=lambda h: "NOT CURRENT" in h[1])
    return page, url, hits


def _permits_for_object(op, page: str, url: str) -> list[DPPPermit]:
    tab = re.search(r"PosseSubmitLink\((?:&#39;|')[^)]*?,\s*(\d+),\s*(\d+)\)\"><span[^>]*>\s*Building/Sign Permits",
                    page)
    if not tab:
        raise DPPError("Building/Sign Permits tab not found on DPP page")
    page2, _ = _post(op, url, {
        "currentpaneid": _hidden(page, "currentpaneid"), "paneid": tab.group(2), "functiondef": tab.group(1),
        "sortcolumns": "{}", "datachanges": _hidden(page, "datachanges") + ",('F','',0,0)",
        "comesfrom": "posse", "changesxml": ""})
    return parse_permit_table(page2)


# The property page's "Building/Sign Permits" tab only opens by form POST. These values are the same on every
# property page, and the City accepts them without a session, so a plain HTML form can open the tab directly.
PERMITS_TAB_FORM = {"currentpaneid": "713924", "paneid": "713949", "functiondef": "3", "sortcolumns": "{}",
                    "datachanges": "", "comesfrom": "posse", "changesxml": ""}


def permits_tab_form(url: str, label: str, style: str = "") -> str:
    """HTML form + button that opens the City's Building/Sign Permits tab for a property page URL in a new tab."""
    import html as _h
    fields = "".join(f'<input type="hidden" name="{k}" value="{_h.escape(v)}">' for k, v in PERMITS_TAB_FORM.items())
    return (f'<form method="post" action="{_h.escape(url)}" target="_blank" style="display:contents">{fields}'
            f'<button type="submit" style="{style}">{label}</button></form>')


OWNERS_PANE = "713955"  # the property page's "Owners" tab (same on every property, like the permits tab)
_OWNER_ROW = re.compile(r"^\s*([A-Za-z ]+?):\s*(.+?)\s+Pct:.*?Address:\s*(.*)$")


def format_owner(raw: str) -> str:
    """City owner records to readable names: "CHEN,DAIFANG" -> "Daifang Chen",
    "SUEDA,DEAN T/WANDA C TR" -> "Dean T & Wanda C Sueda (trust)"."""
    r = re.sub(r"\s+", " ", raw).strip(" ,")
    trust = bool(re.search(r"\b(TR|TRS|TRUST|TRUSTEE|TRUSTEES)$", r))
    r = re.sub(r"\s*\b(TR|TRS|TRUSTEE|TRUSTEES)$", "", r)
    if "," in r and not re.search(r"\b(LLC|INC|CORP|LTD|TRUST|ASSN|CO)\b", r):
        last, first = r.split(",", 1)
        r = f"{' & '.join(x.strip() for x in first.split('/'))} {last.strip()}"
    r = r.title()
    return r + (" (trust)" if trust else "")


def fetch_owners(url: str) -> list[tuple[str, str]]:
    """Current owners of record from the property page's Owners tab: [(name, address)]."""
    page, _ = _post(_opener(), url, {**PERMITS_TAB_FORM, "paneid": OWNERS_PANE})
    out = []
    for row in re.findall(r'<tr class="possegrid[^"]*"[^>]*>(.*?)</tr>', page, re.S):
        m = _OWNER_ROW.match(_strip(row))
        if m and m.group(2).strip():
            out.append((format_owner(m.group(2)), m.group(3).strip(" ,")))
    return out


def _object_url(oid: str) -> str:
    return BASE + f"Default.aspx?PossePresentation=TaxMapKey&PosseObjectId={oid}"


def fetch_permits_by_tmk(tmk: str) -> tuple[list[DPPPermit], str]:
    """Return (permits, dpp_page_url) for an 8-digit Oahu TMK."""
    tmk = re.sub(r"\D", "", str(tmk))[:8]
    if len(tmk) != 8:
        raise DPPError("needs an 8-digit TMK")
    op = _opener()
    page, url, hits = _search(op, {"TMK": tmk})
    if not hits and "PosseObjectId=" not in url:
        raise DPPError(f"TMK {tmk} not found on DPP")
    if hits:
        url = _object_url(hits[0][0])
        page, url = _get(op, url)
    return _permits_for_object(op, page, url), url


def split_house(house: str) -> tuple[str, str, str]:
    """'87-890' -> ('87','890',''), '926-A' -> ('','926','A'), '41-37-B' -> ('41','37','B')."""
    m = re.match(r"^(?:(\d{1,3})-)?(\d{1,6})(?:-?([A-Z]\d?))?$", house)
    if not m:
        return "", house, ""
    return m.group(1) or "", m.group(2), m.group(3) or ""


def street_name_only(street: str) -> str:
    """DPP wants the street name without its type ('HAKEAKEA ST' -> 'HAKEAKEA')."""
    from .normalize import SUFFIXES
    toks = street.split()
    if len(toks) > 1 and toks[-1] in set(SUFFIXES) | set(SUFFIXES.values()):
        toks = toks[:-1]
    return " ".join(toks)


def _parcel_rows(page: str) -> list[tuple[str, str]]:
    """[(tmk8, address)] from DPP's multi-result list."""
    t = re.sub(r"<script.*?</script>", " ", page, flags=re.S)
    t = re.sub(r"\s+", " ", _html.unescape(re.sub(r"<[^>]+>", " ", t)))
    rows = []
    for m in re.finditer(r"TMK (\d)-(\d)-(\d{3}):(\d{3}).*?POID=\s*\d+\s+(.+?)\s+\d{2}/\d{2}/\d{4}", t):
        rows.append(("".join(m.group(i) for i in range(1, 5)), m.group(5).strip()))
    return rows


def find_tmk_by_address(house: str, street: str) -> tuple[str, list[str]]:
    """Look up a parcel TMK on DPP from a parsed address. Returns (tmk, other_addresses_listed)."""
    from .normalize import parse_address
    pre, num, suf = split_house(house)
    op = _opener()
    page, url, _hits = _search(op, {"HouseNumberPrefix": pre, "HouseNumber": num, "HouseSuffix": suf,
                                    "StreetName": street_name_only(street)})
    if "PosseObjectId=" in url:
        m = re.search(r"TMK:?\s*(\d)-(\d)-(\d{3}):(\d{3})", re.sub(r"<[^>]+>", " ", page))
        if m:
            return "".join(m.groups()), []
    rows = _parcel_rows(page)
    if not rows and suf:   # letter-suffix houses usually sit on the main house's parcel
        return find_tmk_by_address(f"{pre}-{num}" if pre else num, street)
    if not rows:
        raise DPPError("address not found on DPP")
    want = (house, street)
    exact = [t for t, a in rows if (parse_address(a).house, parse_address(a).street) == want]
    tmk = exact[0] if exact else rows[0][0]
    return tmk, [a for t, a in rows if t != tmk]


_WORK_WORDS = re.compile(r"PV|PHOTO|SOLAR|BATTER|STORAGE|ADD|ALTER|NEW|INSTALL|REPAIR|DEMO|ROOF|ELECT|PLUMB|"
                         r"DWELLING|GARAGE|POOL|FENCE|WALL|REPLACE|ROOM|DECK|KITCHEN|BATH|\bNB\b|\bAL\b|\bAD\b|\bEL\b|\bPL\b",
                         re.I)


def _strip_tags(desc: str) -> str:
    d = re.sub(r"^\(BP #\d+\)\s*", "", desc)
    d = re.sub(r"^ON-LINE PERMIT\s*", "", d)
    return re.sub(r"^(?:\[[^\]]{0,60}\]\s*|\([^)]{0,30}\)\s*)+", "", d)


def owner_name(desc: str) -> str:
    """The name DPP's online permits put before the work description ("SOARES, ETHEL - New Solar ..."), as
    "Ethel Soares"; "" when there is none. Shown from the City's page only, never stored."""
    d = _strip_tags(desc or "")
    m = re.match(r"^.{0,120}?//\s*(.{1,80}?)\s-+\s+.+$", d)
    head = m.group(1) if m else (d.split(" - ", 1)[0] if " - " in d else "")
    head = head.strip(" ,")
    if not head or len(head) > 60 or _WORK_WORDS.search(head) or re.search(r"\d", head):
        return ""
    if head.count(",") == 1:  # "LAST, FIRST" -> "First Last"
        last, first = (x.strip() for x in head.split(","))
        head = f"{first} {last}".strip()
    return head.title() if head.isupper() else head


def clean_description(desc: str) -> str:
    """Drop the owner/applicant name DPP puts before ' - ' (we don't show personal names)."""
    d = re.sub(r"^\(BP #\d+\)\s*", "", desc)
    d = re.sub(r"^ON-LINE PERMIT\s*", "", d)
    d = re.sub(r"^(?:\[[^\]]{0,60}\]\s*|\([^)]{0,30}\)\s*)+", "", d)       # "[TMK: 92019011] [CEP] (12/49) "
    # "92-661 MAKAKILO DR C/13 // Dwayne Dela Pena - NEW PV": address // owner name - work
    m = re.match(r"^.{0,120}?//.{0,80}?\s-+\s+(.+)$", d)
    if m:
        d = m.group(1)
    # peel off leading "NAME - " segments that contain no description of work
    while " - " in d:
        head, tail = d.split(" - ", 1)
        if len(head) > 60 or _WORK_WORDS.search(head):
            break
        d = tail
    return d.strip(" ,") or "(no description)"


# --- Fast path for area checks: the search form's field ids barely change, and both property tabs open without a
# session, so one lot costs a search POST and then the permits + owners tabs fetched side by side.
_FORM: tuple[float, dict] | None = None
FORM_TTL = 600  # seconds a copy of the search form is reused


def _search_form(fresh: bool = False) -> dict:
    global _FORM
    if fresh or not _FORM or time.time() - _FORM[0] > FORM_TTL:
        page, _ = _get(_opener(), SEARCH_URL)
        pane, ids = _field_ids(page)
        fn = re.search(r"PerformSearch_fn\(\)\s*\{.*?PosseSubmitLink\([^,]+,\s*(\d+),\s*(\d+)", page, flags=re.S)
        funcdef, target = (fn.group(1), fn.group(2)) if fn else ("5", str(int(pane) - 1))
        _FORM = (time.time(), {"pane": pane, "tmk_id": ids["TMK"], "funcdef": funcdef, "target": target,
                               "dc": _hidden(page, "datachanges")})
    return _FORM[1]


def _tmk_url(tmk: str) -> str:
    """City property page link for a TMK, via one search POST."""
    for fresh in (False, True):  # a stale form copy reads as "not found": try once more with a fresh one
        f = _search_form(fresh)
        page, url = _post(_opener(), SEARCH_URL, {
            "currentpaneid": f["pane"], "paneid": f["target"], "functiondef": f["funcdef"], "sortcolumns": "{}",
            "datachanges": f"{f['dc']},('C','S0',{f['tmk_id']},'{tmk}'),('F','',0,0)", "comesfrom": "posse",
            "changesxml": ""})
        if "PosseObjectId=" in url:
            return url
        hits = sorted((m.group(1), _strip(row)) for row in re.findall(r"<tr class=\"possegrid\">(.*?)</tr>", page, flags=re.S)
                      if (m := re.search(r"PosseObjectId=(\d+)", row)))
        if hits:
            hits.sort(key=lambda h: "NOT CURRENT" in h[1])  # current parcels first
            return _object_url(hits[0][0])
    raise DPPError(f"TMK {tmk} not found on DPP")


def fetch_lot(tmk: str, url: str | None = None) -> tuple[list[DPPPermit], str, list[tuple[str, str]] | None]:
    """(permits, property page link, current owners) for a TMK; pass a known link to skip the search.
    Owners are only read when no permit mentions a battery (nobody knocks there), else None: the City's site
    answers slowly under load, so every request saved speeds up an area check."""
    tmk = re.sub(r"\D", "", str(tmk))[:8]
    if len(tmk) != 8:
        raise DPPError("needs an 8-digit TMK")
    url = url or _tmk_url(tmk)
    page, _ = _post(_opener(), url, PERMITS_TAB_FORM)
    permits = parse_permit_table(page)
    if not permits:  # nothing listed: double-check the slow way before calling it empty
        permits, url = fetch_permits_by_tmk(tmk)
    if any(p.mentions_battery for p in permits):
        return permits, url, None
    try:
        own = fetch_owners(url)
    except Exception:  # a name is a nice-to-have, never a reason to fail a battery check
        own = []
    return permits, url, own
