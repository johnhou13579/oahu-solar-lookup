"""Quick Check's answer from data shipped with the app, for when the City's DPP site can't be read.

Two sources: the open-data permits (every permit type, but descriptions are mostly blank, so they rarely show a
battery) and the battery permits pulled from the City's new permit system (see portal.py). Names in permit
descriptions are dropped here."""
from __future__ import annotations

from datetime import datetime

import pandas as pd
import streamlit as st

from .. import config as C
from .. import dpp
from .. import portal as P
from . import brand as Bd
from . import common as U
from . import quick as Q

DEAD = ("Cancelled / denied", "Revoked")  # never built: not evidence of solar or a battery


@st.cache_resource(show_spinner=False)
def _index(version: float) -> dict:
    return P.index() if version else {}


def _date(iso: str | None) -> str:
    """'2022-05-24' -> 'May 24, 2022', the way DPP writes it."""
    try:
        return datetime.strptime((iso or "")[:10], "%Y-%m-%d").strftime("%b %d, %Y")
    except ValueError:
        return ""


def _describe(p) -> str:
    """Open data has no description, so say what the permit's flags say."""
    pv = p["pv_install"] or p["pv_expansion"] or p["pv_reinstall"]
    if pv:
        return "Solar electric (PV) installation" + (" with battery storage" if p["battery_install"] else "")
    if p["battery_install"]:
        return "Battery storage installation"
    if p["pv_removal"]:
        return "Removal of solar equipment"
    if p["solar_thermal"]:
        return "Solar water heating"
    work = [n for n, k in (("electrical", "electricalwork"), ("plumbing", "plumbingwork")) if p[k] == "Y"]
    return "Building permit" + (f" ({', '.join(work)})" if work else "")


def _open_data(property_key: str) -> list[dict]:
    q = f"""SELECT p.app_no, p.permit_no, p.permit_type, p.statusdescription, p.createddate, p.issuedate,
                   p.electricalwork, p.plumbingwork, k.*
            FROM permits p JOIN permit_class k USING (objectid) JOIN property_permits pp USING (objectid)
            WHERE pp.property_key = ? AND pp.shared_link = 0
              AND p.status_category NOT IN ({','.join('?' * len(DEAD))})
            ORDER BY p.permit_date"""
    return [dict(permit_type=p["permit_type"] or "", application_no=p["app_no"] or "", permit_no=p["permit_no"] or "",
                 description=_describe(p), status=p["statusdescription"] or "", created=_date(p["createddate"]),
                 issued=_date(p["issuedate"]))
            for p in U.permits_con().execute(q, (property_key, *DEAD))]


def _from_portal(p: dict) -> dict:
    return dict(permit_type=p["type"], application_no=p["permit"], permit_no="",
                description=dpp.clean_description(p["desc"]), status=p["status"], created=_date(p["created"]),
                issued=_date(p["issued"]))


def saved_card(prop: dict) -> dict:
    """The same card build_card() makes from the City's page, for a home in the permit data."""
    tmk = (prop.get("geo_tmk") or (prop.get("tmks") or "").split(",")[0] or "").strip()
    key, version = prop["property_key"], Bd._portal_version()
    n = U.permits_con().execute("SELECT COUNT(*) FROM properties WHERE geo_tmk = ? AND geo_tmk != ''",
                                (tmk,)).fetchone()[0]
    home = pd.DataFrame([dict(property_key=key, tmk=tmk, house=prop["house"], unit=prop["unit"] or "",
                              shared_parcel=n > 1 or bool(prop["unit"]))])
    bat, none = Bd._match_homes(home, _index(version))
    new = [_from_portal(p) for p in bat.get(key, [])]
    have = {p["application_no"] for p in new}
    c = Q.build_card([p for p in _open_data(key) if p["application_no"] not in have] + new, "")
    c["permit_name"] = c["permit_name_year"] = ""
    if c["emoji"] != "🔋":
        if key not in none:
            c["emoji"], c["verdict"] = "❔", "Battery not settled: the saved data can't tie this lot's permits to one home"
        elif c["has_solar"]:
            c["verdict"] = "No battery found in saved data"
        else:
            c["verdict"] = "No solar found in saved data"
    return c


def source_note() -> str:
    pulled = Bd._portal_pulled(Bd._portal_version())[:10]
    return (f"Saved data, not a live check: permits through {C.COVERAGE_END_LABEL}"
            + (f", battery permits through {_date(pulled)}" if pulled else ""))
