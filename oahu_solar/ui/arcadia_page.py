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
from .. import lacounty as LA
from .. import county_lookup as CL
from .. import walnut_reports as WR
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


def _home(r, place: str = "Arcadia, CA", city=None, installers: bool = True) -> dict:
    brand = r.installer in BRANDS
    bits = [("⭐ " if brand else "") + (r.installer or "Installer not listed")] if installers else []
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
        "go": "https://www.google.com/maps/dir/?api=1&destination=" + urllib.parse.quote(f"{r.address}, {place}"),
        "city": city(r) if city else f'<a href="{html.escape(city_url(r.address))}" target="_blank">🏛 City</a>',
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


# --- Unincorporated LA County areas (EPIC-LA; no installer in the data) ------------------------------------------
EPICLA = "https://losangelescountyca-energovweb.tylerhost.net/apps/selfservice#/search?m=2&fm=1&ps=10&pn=1&em=true&st="


def _epicla(r) -> str:
    """🏛 County: the home's permits in EPIC-LA's public search (by parcel number)."""
    return f'<a href="{html.escape(EPICLA + urllib.parse.quote(r.apn))}" target="_blank">🏛 County</a>'


def _aca_link(r) -> str:
    """🏛 City: the city's Accela permit search (deep links to a permit are blocked by the site's firewall);
    the permit numbers are in the home's details."""
    agency = LA.ACA.get(r.key.split(":")[0], "")
    url = f"https://aca-prod.accela.com/{agency}/Cap/CapHome.aspx?module=Building&TabName=Building"
    return f'<a href="{html.escape(url)}" target="_blank">🏛 City</a>' if agency else ""


def _cityview_link(r) -> str:
    """🏛 City: the home's page on the city's CityView portal (its permits are listed there)."""
    base = LA.CITYVIEW.get(r.key.split(":")[0]) or next(iter(LA.CITYVIEW.values()))
    url = f"{base}/Property/PropertyReview?searchKey=code&searchValue=PRO{r.apn}"
    return f'<a href="{html.escape(url)}" target="_blank">🏛 City</a>'


@st.cache_data(ttl=900, show_spinner=False)
def _live_county_lookup(address: str, area: str = "rowland", source_version: int = 8):
    return CL.lookup(address, area)


def _summary(result: dict) -> tuple[str, str]:
    """The two answers at a glance. City permits we can't see make a blank 'not known', never 'no'."""
    hidden = result['area'] == 'westcovina' and result['in_city'] is not False
    dated = result['solar_issued']
    if dated:
        pv = f"Yes · {dated[:4]}" + (" (permit expired)" if result['expired_solar'] and not result['solar_completed'] else "")
    elif result['pv_seen']:
        pv = "Yes · year not on record"
    else:
        pv = "Not known" if hidden or not result['matched'] or result['warnings'] else "No permit found"
        if pv == "No permit found" and result['area'] == 'walnut' and result['in_city'] is not False:
            pv = "None since Mar 2016"   # where the city's reports start
    if result['battery']:
        battery = "Yes" + (f" · {result['battery_issued'][:4]}" if result['battery_issued'] else "")
    elif (hidden or not result['matched'] or result['warnings']
          or (result['area'] == 'walnut' and result['in_city'] is not False)):
        battery = "Not known"
    else:
        battery = "No permit found"
    return pv, battery


def _walnut_record(row: dict):
    """The permit's own line in the city's monthly report, with its neighbours."""
    with st.expander(f"📄 {row['date']} · {row['type']} · permit {row['permit'] or 'number blank'}"):
        st.caption(f"City of Walnut · {row['report']} · Excel row {row['row']}")
        near = [r for r in WR.report_rows(row['report']) if abs(r['row'] - row['row']) <= 4]
        table = pd.DataFrame([{'': '➡️' if r['row'] == row['row'] else '', 'Row': r['row'], 'Permit #': r['permit'],
                               'CR #': r['receipt'], 'Date': r['date'], 'Permit type': r['type'],
                               'Address': r['address'], 'Valuation': r['valuation']} for r in near])
        st.dataframe(table, hide_index=True, use_container_width=True)
        if row['match'] in ('spelling', 'street'):
            st.caption(f"The report spells this address “{row['address']}”; matched to {row['county_address']}.")


def _address_lookup(area: str = "rowland"):
    city, zipcode = CL.LOOKUP_AREAS[area]
    result_key = f"{area}_lookup_result_v8"
    st.markdown(f"#### Look up a {city} address")
    if area == "walnut":
        months = WR.load()['reports']
        st.info(f"Checks the City of Walnut's monthly building reports ({months[0]['month']} to {months[-1]['month']}) and LA County records. The city's reports list solar permits but never say whether there's a battery.")
        st.link_button("City of Walnut Building & Safety", CL.WALNUT_BUILDING)
    if area == "westcovina":
        st.info("Checks LA County records, which cover West Covina addresses outside the city limits. Homes inside the city get permits from the City, which doesn't publish them, so those show as not known.")
    with st.form(f"{area}_permit_lookup"):
        address = st.text_input("Property address", placeholder=f"House number and street, {city}, CA {zipcode}")
        submitted = st.form_submit_button("Look up solar & battery permits")
    if submitted:
        st.session_state.pop(result_key, None)
        try:
            with st.spinner("Checking permit records…"):
                st.session_state[result_key] = _live_county_lookup(address, area)
        except ValueError as exc:
            st.warning(str(exc))
        except Exception:
            st.error("County records are unavailable right now. Try again or use the county search below.")
            st.link_button("Open county permit search", EPICLA + urllib.parse.quote(address))
    result = st.session_state.get(result_key)
    if not result:
        return
    st.write(f"**{result['address']}** · {result['city']}")
    pv, battery = _summary(result)
    a, b = st.columns(2)
    a.metric("☀️ PV", pv)
    b.metric("🔋 Battery", battery)
    if area == "westcovina" and result['in_city'] is not False:
        st.warning(("This home is inside West Covina city limits, so its permits are with the City, not the county. "
                    if result['in_city'] else "Could not tell if this home is inside the city limits. ")
                   + "The City doesn't publish building permits online; ask its Building Division (626-939-8425) or file a records request.")
        st.link_button("West Covina Building Division", CL.WEST_COVINA_BUILDING)
        st.link_button("West Covina public records request", CL.WEST_COVINA_RECORDS)
    if result["city"] != city:
        st.info(f"The parcel is listed as {result['city']}. Its city permit portal was also checked.")
    if result['address'] != result['requested_address']:
        st.info(f"County address match: {result['address']} (you entered {result['requested_address']}). The house number and street name match; the county writes the street suffix or N/S/E/W differently.")
    for warning in result["warnings"]:
        st.warning(warning)
    if result["apns"]:
        st.caption("Parcel: " + ", ".join(result["apns"]))
    a, b = st.columns(2)
    a.metric("PV permit issued", result['solar_issued'] or "Not found")
    b.metric("PV permit finaled / completed", result['solar_completed'] or "Not confirmed")
    st.caption("These are permit dates, not the exact installation date. Completion is shown only for a finaled or completed solar permit. Live results are cached for 15 minutes.")
    if result['expired_solar']:
        st.warning("An issued solar permit is marked Expired. Its issue date is shown, but it does not confirm completed installation. Check the permit status and inspections below.")
    if result['battery']:
        st.success("Battery listed on a solar permit." if result['battery_same_permit'] else "Battery listed on a separate permit for this parcel.")
    elif area == "walnut" and result['in_city'] is not False:
        st.info("Battery: not known. The city's reports give only a permit type, never battery details, and no county record mentions one. A later electrical permit below could be a battery, but the report doesn't say.")
    else:
        st.info("Battery: not confirmed — no battery evidence found in the retrieved permit descriptions. Scanned PDFs have not been automatically read; this does not prove there is no battery.")
    if not result['matched']:
        st.warning("No matching address or parcel was identified in the available sources. Historical permits cannot be checked without a parcel; installation date and battery status remain unknown.")
    elif not result['permits']:
        st.info("Address found, but no solar or battery permits were identified in the available records.")
    if result['permits']:
        st.dataframe(pd.DataFrame(result['permits']).drop(columns=['Direct link', 'Report', 'Report row'], errors='ignore'),
                     hide_index=True, use_container_width=True,
                     column_config={'Source URL': st.column_config.LinkColumn('Record', display_text='Open record')})
        st.caption("Records are joined by parcel and may include other addresses on that parcel. Excluded records are canceled, expired, or otherwise inactive and do not count toward the summary.")
    for p in [p for p in result['permits'] if p['Source URL']]:
        st.link_button(f"Open record · {p['Permit'] or p['Type']}", p['Source URL'])
    if result['city_rows']:
        st.markdown("**City of Walnut records for this address**")
        for row in result['city_rows']:
            _walnut_record(row)
    st.link_button("View EPIC-LA public records", EPICLA + urllib.parse.quote(result['apns'][0] if result['apns'] else result['address']))
    for apn in result['apns']:
        st.link_button(f"Historical Permit Viewer · {apn}", CL.HISTORY_VIEWER + apn)
        if result["city"] == "Diamond Bar":
            city_url = next((p['Property URL'] for p in result['permits']
                             if p['Parcel'] == apn and p.get('Property URL')), CL.DB.property_url(apn))
            st.link_button(f"Diamond Bar CityView · {apn}", city_url)
    if result['documents']:
        with st.expander(f"Scanned county documents ({len(result['documents'])})"):
            st.caption("These are the parcel's archived PDFs. File upload dates are not installation dates. Open a scan to verify details missing from the permit description.")
            for document in result['documents']:
                st.link_button(document['File'], document['URL'])
    with st.expander("Sources checked"):
        st.dataframe(pd.DataFrame(result['sources']), hide_index=True, use_container_width=True)
    st.caption("The live lookup includes historical records that may be missing from saved solar-home lists.")


def county_area_page(slug: str, title: bool = True):
    area = CL.LOOKUP_AREAS[slug][0] if slug in CL.LOOKUP_AREAS else LA.AREAS[slug]
    if title:
        st.markdown(f"### 🏘 {area}, CA — Solar Homes")
    if slug in CL.LOOKUP_AREAS:
        _address_lookup(slug)
    path = LA.db_path(slug)
    if not path and slug in CL.LOOKUP_AREAS:
        return
    if not path:
        st.info(f"The {area} data hasn't been built yet. On the Mac: `python -m oahu_solar.lacounty {slug}`")
        return
    df, meta = _homes(str(path), path.stat().st_mtime)
    terros = meta.get("source") == "aca"        # installer known (Sunrun) only for the city permit sites
    aca = meta.get("source") == "aca"
    unknown = meta.get("battery_known") == "0"
    show = st.segmented_control("Show", (["All solar"] if unknown else ["No battery", "All solar"]) + ["📅 Visits"],
                                key=f"la_{slug}_show", default="All solar" if unknown else "No battery",
                                label_visibility="collapsed")
    if show == "📅 Visits":
        _visits_view(arcadia=True)
        return
    q = st.text_input("Search", key=f"la_{slug}_q", label_visibility="collapsed",
                      placeholder=f"Street or address (blank = all of {area})")
    hits = df
    if q.strip():
        n = CL.street_address(q)
        hits = hits[hits["address"].map(CL.street_address).str.contains(re.escape(n), regex=True)
                    | hits["street"].map(CL.street_address).str.contains(re.escape(n), regex=True)]
    total, n_bat = len(hits), int(hits["has_battery"].sum())
    if show != "All solar":
        hits = hits[hits["has_battery"] == 0]
    hits = hits.sort_values(["street", "sort_house"])
    if unknown:
        st.caption(f"{total:,} Sunrun homes · battery not shown on the city's permit site"
                   + (f" · showing the first {MAP_MAX:,}" if len(hits) > MAP_MAX else ""))
    else:
        st.caption(f"{total:,} {'Sunrun' if terros else 'solar'} homes · {total - n_bat:,} with no battery permit "
                   f"on record · {n_bat:,} with one" + (f" · showing the first {MAP_MAX:,}" if len(hits) > MAP_MAX else ""))
    if hits.empty:
        st.warning("No homes match the saved list and current filter. Try All solar or use the live address lookup where available.")
        return
    shown = hits.head(MAP_MAX)
    geo = shown.dropna(subset=["lat", "lon"])
    bounds = ([[geo.lat.min(), geo.lon.min()], [geo.lat.max(), geo.lon.max()]] if len(geo) else None)
    sig = hashlib.md5((f"la-{slug}|" + "|".join(shown["key"])).encode()).hexdigest()[:12]
    place = f"{area}, CA"
    cv = meta.get("source") == "cityview"
    link = _aca_link if aca else _cityview_link if cv else _epicla
    homes = [_home(r, place, link, installers=terros) for r in shown.itertuples()]
    for h, r in zip(homes, shown.itertuples()):
        if unknown or r.solar_source == "battery unknown":
            h["verdict"] = "Battery: not listed on the city's permit site"
    F.render(homes, bounds, route=False, sig=sig,
             place=place, sync=_sync())
    if aca and unknown:
        st.caption(f"Every permit pulled under Sunrun's license (CSLB 750184) on the City of {area}'s permit site, "
                   f"{meta.get('first', '')} to {meta.get('last', '')}. The city's site doesn't show the job "
                   "description, so whether a home has a battery can't be told here. Pins are approximate.")
        return
    if aca:
        st.caption(f"Every permit pulled under Sunrun's license (CSLB 750184) on the City of {area}'s permit site, "
                   f"{meta.get('first', '')} to {meta.get('last', '')}; apartments and commercial jobs left out. "
                   "Battery = a Sunrun permit mentioning a battery / ESS. A battery put in later by another company "
                   "wouldn't show here. Homes whose permits carry no description say “Battery: not listed”. Pins are placed by street address (approximate).")
        return
    if cv:
        st.caption(f"From the City of {area}'s permit portal (CityView), permits {meta.get('first', '')} to "
                   f"{meta.get('last', '')}; {int(meta.get('checked', 0)):,} homes checked so far (the city's site "
                   "lists permits one property at a time, so this fills in over time). The city doesn't show the "
                   "installer, so Sunrun homes can't be picked out. “No battery permit on record” is not proof "
                   "there's no battery.")
        return
    if meta.get("source") == "list":
        st.caption(f"Solar homes from a Terros territory list, joined to LA County permit records (EPIC-LA), solar "
                   f"permits {meta.get('first', '')} to {meta.get('last', '')}. The county data doesn't name the "
                   "installer, so Sunrun homes can't be picked out here. “No battery permit on record” is not proof "
                   "there's no battery. A pin at “lot center” is the list's own map point.")
        return
    st.caption(f"From LA County Public Works' permit records (EPIC-LA), {meta.get('first', '')} to "
               f"{meta.get('last', '')}. Solar put in before 2018 only shows if a later permit (a re-roof, a "
               "battery) mentions it. “No battery permit on record” is not proof there's no battery. The county's "
               "data doesn't name the installer, so Sunrun / Vivint homes can't be picked out here.")


def rowland_page():
    st.markdown("### 🏘 SoCal Solar Homes")
    areas = {**LA.AREAS, **{s: value[0] for s, value in CL.LOOKUP_AREAS.items()}, "buenapark": "Buena Park"}
    slugs = [s for s in areas if LA.db_path(s) or s in CL.LOOKUP_AREAS or s == "buenapark"]
    if not slugs:
        st.info("No area data yet. On the Mac: `python -m oahu_solar.lacounty terros` / `... aca`")
        return
    slug = st.selectbox("Area", slugs, key="la_area", label_visibility="collapsed",
                        format_func=lambda s: areas[s])
    if slug == "buenapark":
        from .buena_park_page import page
        page()
    else:
        county_area_page(slug, title=False)
