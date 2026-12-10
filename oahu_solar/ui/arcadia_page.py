"""Arcadia, CA: homes with a residential solar permit, and whether a battery permit is on record.
Built from the City of Arcadia's monthly permit reports (see oahu_solar/arcadia.py). Separate from the Oahu data."""
from __future__ import annotations

import hashlib
import html
import json
import re
import sqlite3
import urllib.parse

import pandas as pd
import streamlit as st

from .. import arcadia as A
from . import fieldmap as F
from .brand import _sync, _visits_view

# The city's EDGE permit portal (Tyler EnerGov): a public permit search, opened with the home's address filled in
EDGE = "https://arcadiaca-energovpub.tylerhost.net/Apps/SelfService#/search?m=2&fm=2&ps=50&pn=1&em=true&st="


def city_url(address: str) -> str:
    return EDGE + urllib.parse.quote(address)
BRANDS = ("Sunrun", "Vivint")
MAP_MAX = 1500


@st.cache_data(show_spinner=False)
def _homes(path: str, mtime: float) -> tuple[pd.DataFrame, dict]:
    con = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    df = pd.read_sql_query("SELECT * FROM homes", con)
    meta = dict(con.execute("SELECT k, v FROM meta").fetchall())
    con.close()
    df["sort_house"] = df["address"].map(lambda a: int(m.group()) if (m := re.match(r"\d+", a)) else 0)
    return df, meta


def _details(permits_json: str) -> str:
    rows = []
    for p in json.loads(permits_json):
        label = {"solar": "Solar", "solar+battery": "Solar + battery", "battery": "Battery",
                 "solar_seen": "Existing solar noted"}.get(p["kind"], p["kind"])
        cls = "bat" if "battery" in p["kind"] else "pv"
        who = f" · {html.escape(p['installer'])}" if p["installer"] else ""
        rows.append(f"<div class='qc-p {cls}'><span class='qc-d'>{p['date']}</span> · <b>{label}</b>{who} · "
                    f"{html.escape(p['desc'] or p['section'])} <span class='qc-d'>({html.escape(p['permit'])})</span></div>")
    return "".join(rows)


def _title(name: str) -> str:
    """'LEE,JOHN S' -> 'Lee, John S'; trust wording kept readable."""
    name = re.sub(r"\s*,\s*", ", ", name.strip())
    return " ".join(w.capitalize() for w in name.split()).replace(" And ", " & ").replace(" Trs ", " Trustees, ")


def _home(r) -> dict:
    brand = r.installer in BRANDS
    bits = [("⭐ " if brand else "") + (r.installer or "Installer not listed")]
    if r.solar_year:
        bits.append(f"solar {r.solar_year}")
    elif r.solar_source != "new system":
        bits.append("solar (seen on a later permit)")
    if pd.notna(r.kw) and r.kw:
        bits.append(f"{r.kw:g} kW")
    return {
        "key": "arc:" + r.key, "addr": r.address,
        "lat": None if pd.isna(r.lat) else float(r.lat), "lon": None if pd.isna(r.lon) else float(r.lon),
        "status": "bat" if r.has_battery else "nobat", "spot": r.spot,
        "meta": " · ".join(bits),
        "verdict": (f"Battery permit {r.battery_date}" if r.has_battery else "No battery permit on record"),
        "owner": _title(getattr(r, "owner", "") or ""),
        "owner_note": (f"Owner on permit, {r.owner_date[:4]} — may have changed" if getattr(r, "owner", "") else ""),
        "dist": "",
        "go": "https://www.google.com/maps/dir/?api=1&destination=" + urllib.parse.quote(f"{r.address}, Arcadia, CA"),
        "city": f'<a href="{html.escape(city_url(r.address))}" target="_blank">🏛 City</a>',
        "details": _details(r.permits),
    }


def arcadia_page():
    st.markdown("### 🌴 Arcadia, CA — Solar Homes")
    path = A.db_path()
    if not path:
        st.info("The Arcadia data hasn't been built yet. On the Mac: `python -m oahu_solar.arcadia`")
        return
    df, meta = _homes(str(path), path.stat().st_mtime)
    c1, c2 = st.columns(2)
    show = c1.segmented_control("Show", ["No battery", "All solar", "📅 Visits"], key="ar_show", default="No battery",
                                label_visibility="collapsed")
    if show == "📅 Visits":
        _visits_view(arcadia=True)
        return
    counts = df["installer"].replace("", "Installer not listed").value_counts()
    opts = ["All installers"] + [b for b in BRANDS if b in counts] + [i for i in counts.index if i not in BRANDS]
    inst = c2.selectbox("Installer", opts, key="ar_inst", label_visibility="collapsed",
                        format_func=lambda i: i if i == "All installers" else
                        f"{'⭐ ' if i in BRANDS else ''}{i} ({counts[i]})")
    q = st.text_input("Search", key="ar_q", label_visibility="collapsed",
                      placeholder="Street, address or owner — e.g. Santa Anita, 1032 Hampton Rd (blank = all of Arcadia)")
    hits = df
    if q.strip():
        n = re.sub(r"[^A-Z0-9 ]", "", q.upper()).strip()
        hits = hits[hits["address"].str.contains(re.escape(n), regex=True)
                    | hits["street"].str.contains(re.escape(n), regex=True)
                    | hits.get("owner", pd.Series("", index=hits.index)).fillna("").str.upper()
                    .str.replace(r"[^A-Z0-9 ]", "", regex=True).str.contains(re.escape(n), regex=True)]
    if inst and inst != "All installers":
        hits = hits[hits["installer"].replace("", "Installer not listed") == inst]
    total, n_bat = len(hits), int(hits["has_battery"].sum())
    if show != "All solar":
        hits = hits[hits["has_battery"] == 0]
    hits = hits.sort_values(["street", "sort_house"])
    st.caption(f"{total:,} solar homes · {total - n_bat:,} with no battery permit on record · {n_bat:,} with one"
               + (f" · showing the first {MAP_MAX:,}" if len(hits) > MAP_MAX else ""))
    if hits.empty:
        st.warning("No homes match. Check the spelling, or choose “All installers”.")
        return
    shown = hits.head(MAP_MAX)
    geo = shown.dropna(subset=["lat", "lon"])
    bounds = ([[geo.lat.min(), geo.lon.min()], [geo.lat.max(), geo.lon.max()]] if len(geo) else None)
    sig = hashlib.md5(("arc|" + "|".join(shown["key"])).encode()).hexdigest()[:12]
    F.render([_home(r) for r in shown.itertuples()], bounds, route=False, sig=sig, place="Arcadia, CA",
             sync=_sync())
    st.caption(f"From the City of Arcadia's monthly permit reports, {meta.get('first', '')} to {meta.get('last', '')}. "
               "Solar put in before mid-2018 only shows if a later permit (a re-roof, a battery) mentions it. "
               "“No battery permit on record” is not proof there's no battery. A few months were published as "
               "scans the app can't read. Installer is the company on the permit; homes whose permit names only a "
               "person (owner or permit runner) say “Installer not listed”. ⭐ = Sunrun / Vivint.")
