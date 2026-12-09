"""Deterministic, transparent solar-PV / battery classification of Honolulu building permits.

Rules were derived from inspecting the real dataset (see reports/classification_validation.md).
The dataset has NO free-text "description of work" column; the descriptive fields are
``proposeduse`` and ``otherwork``.  It does have two Y/N flags: ``solarvpinstallation``
(photovoltaic) and ``solar`` (broader; mostly solar water heaters on new homes).

Every decision records rule ids and matched keywords so results can be audited.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from . import config as C

# ----------------------------------------------------------------------------- status
STATUS_COMPLETED = "Completed (permit closed)"
STATUS_ISSUED = "Issued — not finalized"
STATUS_PENDING = "Pending — not issued"
STATUS_CANCELLED = "Cancelled / denied"
STATUS_REVOKED = "Revoked"
STATUS_OTHER = "Other"

STATUS_MAP = {
    "Permit application closed": STATUS_COMPLETED,
    "Inspection(s) in Progress": STATUS_ISSUED,
    "Fees paid": STATUS_ISSUED,
    "Permit approved to issue": STATUS_PENDING,
    "Printed Building Permit Application": STATUS_PENDING,
    "Plans review in progress": STATUS_PENDING,
    "Start": STATUS_PENDING,
    "Working": STATUS_PENDING,
    "Automatic approval route determined": STATUS_PENDING,
    "Routing determined": STATUS_PENDING,
    "Agency routing determined": STATUS_PENDING,
    "One Time review process": STATUS_PENDING,
    "Job Cancelled": STATUS_CANCELLED,
    "Cancelled - No Plans Uploaded": STATUS_CANCELLED,
    "Denied": STATUS_CANCELLED,
    "Partial refund issued": STATUS_CANCELLED,
    "Full refund issued": STATUS_CANCELLED,
    "Permit revoked": STATUS_REVOKED,
    "Model review only - no BP issued": STATUS_OTHER,
}
STATUS_CATEGORIES = [STATUS_COMPLETED, STATUS_ISSUED, STATUS_PENDING, STATUS_CANCELLED,
                     STATUS_REVOKED, STATUS_OTHER]


def status_category(statusdescription: str) -> str:
    return STATUS_MAP.get((statusdescription or "").strip(), STATUS_OTHER)


# ----------------------------------------------------------------------------- patterns
PV_TEXT = re.compile(
    r"\bPV\b|\bP\.V\.|PHOTO\s?-?VOLTAIC|SOLAR\s+ELECTRIC|SOLAR\s+PANELS?|SOLAR\s+MODULES?|"
    r"PV\s*(?:PANELS?|MODULES?|SYSTEM|ARRAY)|MICRO\s?-?INVERTERS?|SOLAR\s+PV|\bSOLR\s+[BP]V\b|"
    r"SOLAR\s+ARRAY|SOLAR\s+CANOPY|SOLAR\s+FARM|GRID[- ]TIED")
SOLAR_THERMAL_TEXT = re.compile(
    r"SOLAR\s+(?:WATER|HOT\s+WATER|THERMAL|HEATER|HEATING)|\bSWH\b|WATER\s+HEAT|SOLAR\s+POOL")
BATTERY_TEXT = re.compile(
    r"BATTER(?:Y|IES|Y'S)?\b|BATTERPACK|POWER\s?WALL|ENERGY\s+STORAGE|STORAGE\s+BATT|\bBATT\b|"
    r"\bB?ESS\b|ENCHARGE|IQ\s+BATTERY|PWRCELL|FRANKLIN\s?WH|LG\s+CHEM|SONNEN|ENPHASE\s+(?:IQ|ENCHARGE)")
BATTERY_NEGATION = re.compile(
    r"\bNO\s+BATTER|WITHOUT\s+BATTER|W/O\s+BATTER|BATTERY[- ]READY|BATTERY[- ]COMPATIBLE|"
    r"FUTURE\s+BATTER|PROVISIONS?\s+FOR\s+(?:FUTURE\s+)?BATTER|PREP(?:ARED|ARATION)?\s+FOR\s+BATTER|"
    r"READY\s+FOR\s+BATTER|STORAGE[- ]READY")
BATTERY_UNRELATED = re.compile(
    r"TELE\s?-?C?OMM?UNICATION|TELECOM|ANTENNA|CELL\s+SITE|CELL\s+TOWER|WIRELESS|VERIZON|AT&T|"
    r"T-MOBILE|SPRINT|\bRADIO\b|SMOKE|FIRE\s+ALARM|ALARM\s+PANEL|EMERGENCY\s+LIGHT|EXIT\s+SIGN|"
    r"GATE\s+OPERATOR|\bUPS\b|UNINTERRUPTIBLE|5G\b|\bCOMMUNICATOR\b")
BATTERY_ONLY = re.compile(r"BATTER(?:Y|IES)\s+(?:STORAGE\s+|BACK[- ]?UP\s+)?ONLY|STORAGE\s+ONLY")
REMOVAL = re.compile(r"\bREMOV(?:E|AL|ING|ED)\b|UNINSTALL|DECOMMISSION|DISMANTL|TAKE\s+DOWN|\bDEMO(?:LISH|LITION)?\s+(?:EX|EXIST|PV|SOLAR)")
REINSTALL = re.compile(r"R\s?&\s?R\b|\bR\s?/\s?R\b|RE-?INSTALL|REMOVE\s+(?:AND|&)\s+(?:RE|REPLACE)|DETACH\s+(?:AND|&)\s+RE")
REMOVAL_PV_OBJ = re.compile(r"\bPV\b|PHOTO|SOLAR|(?<!ELECTRICAL )(?<!ELEC )(?<!MAIN )(?<!SERVICE )(?<!BREAKER )PANELS?\b(?!\s*BOARD)|MODULE|INVERTER|ARRAY")
REMOVAL_BAT_OBJ = re.compile(r"BATTER|POWER\s?WALL|ENERGY\s+STORAGE")
EXPANSION = re.compile(
    r"\bADD(?:ING|ITIONAL|ITION)?\s+(?:\(?\d+\)?\s+)?(?:NEW\s+)?(?:PV|PANELS?|MODULES?|SOLAR|PHOTO)|"
    r"\bEXPAN(?:D|SION)\b|EXISTING\s+PV.*\bADD|PV\s+ADD[- ]?ON|\bADD[- ]ON\b.*PV")
BATTERY_ADDON = re.compile(r"ADD[- ]?ON|\bADD\b|RETROFIT|EXISTING\s+PV|EX\.?\s+PV")


@dataclass
class PermitClassification:
    pv_install: bool = False
    pv_removal: bool = False
    pv_reinstall: bool = False
    pv_expansion: bool = False
    battery_install: bool = False
    battery_removal: bool = False
    battery_excluded: bool = False
    solar_thermal: bool = False
    status_category: str = STATUS_OTHER
    rules: list = field(default_factory=list)
    keywords: list = field(default_factory=list)
    reason: str = ""

    @property
    def relevant(self) -> bool:
        return any([self.pv_install, self.pv_removal, self.pv_reinstall, self.battery_install,
                    self.battery_removal])


def _hits(rx: re.Pattern, text: str) -> list[str]:
    return list(dict.fromkeys(m.group(0).strip() for m in rx.finditer(text)))


def classify_permit(proposeduse: str, otherwork: str, solarvpinstallation: str, solar: str,
                    statusdescription: str, electricalwork: str | None = None,
                    plumbingwork: str | None = None) -> PermitClassification:
    text = f"{proposeduse or ''} | {otherwork or ''}".upper()
    text = re.sub(r"\s+", " ", text)
    c = PermitClassification(status_category=status_category(statusdescription))
    reasons = []

    pv_flag = (solarvpinstallation or "").strip().upper() == "Y"
    solar_flag = (solar or "").strip().upper() == "Y"
    pv_kw = _hits(PV_TEXT, text)
    bat_kw = _hits(BATTERY_TEXT, text)
    removal_kw = _hits(REMOVAL, text)
    reinstall_kw = _hits(REINSTALL, text)

    # ---- removals / remove-and-reinstall
    if removal_kw or reinstall_kw:
        if reinstall_kw and REMOVAL_PV_OBJ.search(text):
            c.pv_reinstall = True
            c.rules.append("PV_REMOVE_REINSTALL")
            c.keywords += reinstall_kw
            reasons.append("PV remove-and-reinstall (implies an existing system)")
        elif removal_kw:
            if REMOVAL_PV_OBJ.search(text):
                c.pv_removal = True
                c.rules.append("PV_REMOVAL")
                c.keywords += removal_kw
                reasons.append("text describes removal of PV equipment")
            if REMOVAL_BAT_OBJ.search(text) and BATTERY_UNRELATED.search(text):
                c.battery_excluded = True
                c.rules.append("BATTERY_UNRELATED_REMOVAL")
                c.keywords += _hits(BATTERY_UNRELATED, text)
                reasons.append("removal of telecom/alarm/UPS batteries — not energy storage")
            elif REMOVAL_BAT_OBJ.search(text):
                c.battery_removal = True
                c.rules.append("BATTERY_REMOVAL")
                c.keywords += removal_kw
                reasons.append("text describes removal of battery equipment")

    battery_only = bool(BATTERY_ONLY.search(text))

    # ---- photovoltaic
    if not c.pv_removal:
        if pv_flag:
            c.rules.append("PV_FLAG")
            c.keywords.append("solarvpinstallation=Y")
        if pv_kw:
            c.rules.append("PV_TEXT")
            c.keywords += pv_kw
        if (pv_flag or pv_kw) and battery_only:
            c.rules.append("PV_SUPPRESSED_BATTERY_ONLY")
            reasons.append("text says battery only — not counted as a PV installation")
        elif pv_flag or pv_kw:
            c.pv_install = True
            src = "PV flag" if pv_flag else "PV keywords"
            reasons.append(f"photovoltaic installation ({src}{' + keywords' if pv_flag and pv_kw else ''})")
        if c.pv_install and EXPANSION.search(text):
            c.pv_expansion = True
            c.rules.append("PV_EXPANSION")
            c.keywords += _hits(EXPANSION, text)
            reasons.append("addition/expansion of PV")

    # ---- online permits (2017+) often have a blank description and solarvpinstallation=N even for
    # rooftop PV; DPP's own page shows e.g. "New Solar Photovoltaic Installation with Battery Storage".
    # solar=Y + electrical work + no plumbing is PV (a solar water heater needs plumbing).
    st_kw = _hits(SOLAR_THERMAL_TEXT, text)
    elec = (electricalwork or "").strip().upper() == "Y"
    plumb = (plumbingwork or "").strip().upper() == "Y"
    if (solar_flag and not pv_flag and not pv_kw and not st_kw and elec and not plumb
            and not c.pv_removal and not battery_only):
        c.pv_install = True
        pv_flag = True   # treat as PV from here on (not solar thermal)
        c.rules.append("SOLAR_FLAG_ELECTRICAL")
        c.keywords.append("solar=Y + electrical, no plumbing")
        reasons.append("solar flag with electrical work and no plumbing — PV (description blank in open data; "
                       "battery not visible here, check DPP)")
    if (solar_flag and not pv_flag and not pv_kw) or (st_kw and not c.pv_install):
        c.solar_thermal = True
        c.rules.append("SOLAR_FLAG_NOT_PV" if solar_flag and not st_kw else "SOLAR_THERMAL_TEXT")
        c.keywords += st_kw or ["solar=Y (no PV flag)"]
        reasons.append("solar flag without PV (typically solar water heater) — not counted as PV")

    # ---- battery
    if bat_kw and not c.battery_removal:
        neg = _hits(BATTERY_NEGATION, text)
        unrel = _hits(BATTERY_UNRELATED, text)
        if neg:
            c.battery_excluded = True
            c.rules.append("BATTERY_NEGATED")
            c.keywords += neg
            reasons.append("battery mentioned only as negation / battery-ready / future provision")
        elif unrel:
            c.battery_excluded = True
            c.rules.append("BATTERY_UNRELATED")
            c.keywords += unrel
            reasons.append("battery is telecom / alarm / UPS / gate equipment — not energy storage")
        else:
            c.battery_install = True
            c.rules.append("BATTERY_TEXT")
            c.keywords += bat_kw
            reasons.append("battery / energy-storage installation described")
            if BATTERY_ADDON.search(text):
                c.rules.append("BATTERY_ADDON")

    c.keywords = list(dict.fromkeys(c.keywords))
    c.reason = "; ".join(reasons) if reasons else "no solar PV or battery indicators"
    return c


# ----------------------------------------------------------------------------- property level
@dataclass
class PropertySummary:
    solar_status: str = "Not found"      # Recorded / Not found / Uncertain
    battery_status: str = "Not found"
    classification: str = C.CLS_NONE
    first_solar_date: str | None = None
    latest_solar_date: str | None = None
    first_battery_date: str | None = None
    latest_battery_date: str | None = None
    solar_contractor: str = ""
    solar_permit_status: str = ""
    battery_permit_status: str = ""
    n_permits: int = 0
    n_solar_permits: int = 0
    n_battery_permits: int = 0
    has_pv_removal: bool = False
    has_battery_removal: bool = False
    has_pv_expansion: bool = False
    combined_install: bool = False
    review_flags: list = field(default_factory=list)


GOOD = {STATUS_COMPLETED}
OPEN = {STATUS_ISSUED, STATUS_PENDING, STATUS_OTHER}
DEAD = {STATUS_CANCELLED, STATUS_REVOKED}


def summarize_property(permits: list[dict]) -> PropertySummary:
    """permits: dicts with keys pv_install, pv_removal, pv_reinstall, pv_expansion,
    battery_install, battery_removal, status_category, permit_date, contractor_name."""
    s = PropertySummary(n_permits=len(permits))
    pv = [p for p in permits if p["pv_install"] or p["pv_reinstall"]]
    bat = [p for p in permits if p["battery_install"]]
    s.n_solar_permits, s.n_battery_permits = len(pv), len(bat)
    s.has_pv_removal = any(p["pv_removal"] and p["status_category"] not in DEAD for p in permits)
    s.has_battery_removal = any(p["battery_removal"] and p["status_category"] not in DEAD for p in permits)
    s.has_pv_expansion = any(p["pv_expansion"] and p["status_category"] in GOOD for p in pv)
    s.combined_install = any(p["pv_install"] and p["battery_install"] for p in permits)

    def evaluate(items, label):
        done = sorted([p for p in items if p["status_category"] in GOOD], key=lambda p: p["permit_date"] or "")
        # An unfinished/cancelled permit whose job location is a *different* house (it only names this
        # property in its parcel address) does not change this property's status; it is flagged instead.
        open_ = [p for p in items if p["status_category"] in OPEN and not p.get("shared")]
        dead = [p for p in items if p["status_category"] in DEAD and not p.get("shared")]
        other = [p for p in items if p["status_category"] not in GOOD and p.get("shared")]
        if other:
            s.review_flags.append(f"{len(other)} unfinished/cancelled {label} permit(s) for another address "
                                  "on the same parcel record")
        if done and all(p.get("shared") for p in done):
            status = "Uncertain"
            basis = done
            s.review_flags.append(f"{label} permit record(s) list more than one address — verify which property")
        elif done:
            status = "Recorded"
            basis = [p for p in done if not p.get("shared")] or done
            if dead:
                s.review_flags.append(f"{len(dead)} cancelled/revoked {label} permit(s) also on record")
        elif open_:
            status = "Uncertain"
            basis = sorted(open_, key=lambda p: p["permit_date"] or "")
            s.review_flags.append(f"{label} permit(s) issued or pending but not finalized")
        elif dead:
            status = "Uncertain"
            basis = []
            s.review_flags.append(f"only cancelled/revoked {label} permit(s) on record")
        else:
            status, basis = "Not found", []
        return status, basis

    s.solar_status, pv_basis = evaluate(pv, "solar PV")
    s.battery_status, bat_basis = evaluate(bat, "battery")
    if pv_basis:
        s.first_solar_date = pv_basis[0]["permit_date"]
        s.latest_solar_date = pv_basis[-1]["permit_date"]
        s.solar_contractor = next((p["contractor_name"] for p in pv_basis if p.get("contractor_name")), "")
        s.solar_permit_status = pv_basis[-1]["status_label"] if "status_label" in pv_basis[-1] else pv_basis[-1]["status_category"]
    if bat_basis:
        s.first_battery_date = bat_basis[0]["permit_date"]
        s.latest_battery_date = bat_basis[-1]["permit_date"]
        s.battery_permit_status = bat_basis[-1].get("status_label", bat_basis[-1]["status_category"])
    if s.has_pv_removal:
        s.review_flags.append("solar PV removal record")
    if s.has_battery_removal:
        s.review_flags.append("battery removal record")

    if s.has_pv_removal or s.has_battery_removal:
        s.classification = C.CLS_UNCERTAIN
    elif s.solar_status == "Recorded" and s.battery_status == "Recorded":
        s.classification = C.CLS_SOLAR_AND_BATTERY
    elif s.solar_status == "Recorded" and s.battery_status == "Not found":
        s.classification = C.CLS_SOLAR_NO_BATTERY
    elif s.battery_status == "Recorded" and s.solar_status == "Not found":
        s.classification = C.CLS_BATTERY_NO_SOLAR
    elif s.solar_status == "Not found" and s.battery_status == "Not found":
        s.classification = C.CLS_NONE
    else:
        s.classification = C.CLS_UNCERTAIN
    return s
