"""Shared Streamlit helpers: connections, data frames, filters, details panel."""
from __future__ import annotations

import json
import urllib.parse
from datetime import date

import pandas as pd
import streamlit as st

from .. import config as C
from .. import permits_db, tracker as T
from ..lookup import LookupResult, Matcher, age_bucket, permit_tags, solar_age_years

CLASS_DOT = {
    C.CLS_SOLAR_NO_BATTERY: "🟢", C.CLS_SOLAR_AND_BATTERY: "🔵", C.CLS_NONE: "⚪",
    C.CLS_UNCERTAIN: "🟠", C.CLS_NOT_FOUND: "🔴", C.CLS_BATTERY_NO_SOLAR: "🟣",
}

CSS = """
<style>
  .block-container {padding-top: 1.6rem; padding-bottom: 2rem; max-width: 1500px;}
  .notice {background:#fff8e1;border-left:4px solid #f9a825;padding:.55rem .9rem;border-radius:4px;
           font-size:.92rem;margin-bottom:.6rem;color:#4e3b00}
  .legend span {display:inline-block;margin-right:.9rem;font-size:.88rem;white-space:nowrap}
  div[data-testid="stMetricValue"] {font-size:1.55rem}
  @media (max-width: 640px) {
    .block-container {padding-left:.6rem;padding-right:.6rem}
    div[data-testid="stMetricValue"] {font-size:1.2rem}
    button[kind] {min-height:2.8rem}
  }
</style>
"""


# --------------------------------------------------------------------------- connections
@st.cache_resource(show_spinner=False)
def permits_con():
    return permits_db.connect()


@st.cache_resource(show_spinner=False)
def matcher() -> Matcher:
    return Matcher(permits_con())


@st.cache_resource(show_spinner=False)
def tracker_con():
    return T.connect()


@st.cache_data(show_spinner=False)
def permit_meta() -> dict:
    return permits_db.get_meta(permits_con())


def coverage_label() -> str:
    m = permit_meta()
    return f"Honolulu DPP building permits through {C.COVERAGE_END_LABEL} (downloaded {m.get('downloaded_at', '')[:10]})"


def page_header(title: str, subtitle: str | None = None):
    st.markdown(CSS, unsafe_allow_html=True)
    st.title(title)
    if subtitle:
        st.caption(subtitle)
    st.markdown(f"<div class='notice'>⚠️ {C.DATA_NOTICE}</div>", unsafe_allow_html=True)


def legend_html() -> str:
    items = [("🟢", "Solar recorded, no battery record found"), ("🔵", "Solar and battery recorded"),
             ("🟣", "Battery recorded, no solar record"), ("⚪", "No solar/battery records found"),
             ("🟠", "Uncertain / ambiguous"), ("🔴", "Address not found")]
    return "<div class='legend'>" + "".join(f"<span>{d} {t}</span>" for d, t in items) + "</div>"


# --------------------------------------------------------------------------- frames
def nav_links(row: dict) -> dict:
    addr = row.get("display_address") or row.get("input_address") or ""
    q = f"{addr}, Oahu, HI"
    lat, lon = row.get("lat"), row.get("lon")
    if lat is not None and lon is not None and not pd.isna(lat):
        ll = f"{lat:.6f},{lon:.6f}"
        g = f"https://www.google.com/maps/search/?api=1&query={ll}"
        a = f"https://maps.apple.com/?ll={ll}&q={urllib.parse.quote(addr)}"
        d = f"https://www.google.com/maps/dir/?api=1&destination={ll}"
    else:
        g = "https://www.google.com/maps/search/?api=1&query=" + urllib.parse.quote(q)
        a = "https://maps.apple.com/?q=" + urllib.parse.quote(q)
        d = "https://www.google.com/maps/dir/?api=1&destination=" + urllib.parse.quote(q)
    return {"google": g, "apple": a, "directions": d}


def year(d):
    return int(d[:4]) if isinstance(d, str) and d[:4].isdigit() else None


FRAME_COLUMNS = ["uid", "#", " ", "Address", "Matched address", "Solar", "Battery", "First solar year",
                 "Latest solar year", "Solar age", "Age group", "Battery year", "Solar contractor", "Permit status",
                 "Match confidence", "Classification", "Canvass status", "Notes", "Tags", "Lists", "Manual solar",
                 "Manual battery", "Review flags", "Match note", "Location", "Google Maps", "Apple Maps",
                 "Directions", "Date added", "Last checked", "Duplicate of #", "lat", "lon", "coord_source",
                 "property_key", "Coverage"]


def frame_from_rows(rows: list[dict]) -> pd.DataFrame:
    today = date.today()
    out = []
    for r in rows:
        age = solar_age_years(r.get("first_solar_date"), today)
        links = nav_links(r)
        cls = r.get("classification") or C.CLS_NOT_FOUND
        unresolved = not r.get("matched_property_key")
        out.append({
            "uid": r["property_uid"],
            "#": (r.get("position", 0) or 0) + 1 if "position" in r else None,
            " ": CLASS_DOT.get(cls, ""),
            "Address": r.get("submitted_address") or r.get("input_address"),
            "Matched address": r.get("display_address") if not unresolved else "",
            "Solar": r.get("solar_status") or ("—" if cls == C.CLS_NOT_FOUND else ""),
            "Battery": r.get("battery_status") or ("—" if cls == C.CLS_NOT_FOUND else ""),
            "First solar year": year(r.get("first_solar_date")),
            "Latest solar year": year(r.get("latest_solar_date")),
            "Solar age": age,
            "Age group": age_bucket(age) if r.get("solar_status") == "Recorded" else "",
            "Battery year": year(r.get("latest_battery_date")),
            "Solar contractor": r.get("solar_contractor") or "",
            "Permit status": r.get("solar_permit_status") or "",
            "Match confidence": r.get("match_confidence") or C.MATCH_NOT_FOUND,
            "Classification": cls,
            "Canvass status": r.get("canvass_status") or "Not visited",
            "Notes": r.get("notes") or "",
            "Tags": ", ".join(r.get("tags") or []),
            "Lists": ", ".join(r.get("lists") or []),
            "Manual solar": r.get("manual_solar") or "Unknown",
            "Manual battery": r.get("manual_battery") or "Unknown",
            "Review flags": "; ".join(r.get("review_flags") or []),
            "Match note": r.get("match_note") or "",
            "Location": r.get("geocode_status") or C.GEO_PENDING,
            "Google Maps": links["google"],
            "Apple Maps": links["apple"],
            "Directions": links["directions"],
            "Date added": (r.get("first_lookup_at") or "")[:10],
            "Last checked": (r.get("last_lookup_at") or "")[:16].replace("T", " "),
            "Duplicate of #": (r["duplicate_of"] + 1) if r.get("duplicate_of") is not None else None,
            "lat": r.get("lat"), "lon": r.get("lon"),
            "coord_source": r.get("coord_source") or "",
            "property_key": r.get("matched_property_key") or "",
            "Coverage": r.get("coverage_label") or "",
        })
    df = pd.DataFrame(out, columns=FRAME_COLUMNS)
    for c in ("First solar year", "Latest solar year", "Solar age", "Battery year", "#", "Duplicate of #"):
        if c in df:
            df[c] = pd.to_numeric(df[c], errors="coerce").astype("Int64")
    return df


def tracker_rows_by_uid() -> dict[str, dict]:
    return {r["property_uid"]: r for r in T.all_properties(tracker_con())}


def search_frame(search_id: int) -> pd.DataFrame:
    rows = []
    props = tracker_rows_by_uid()
    for it in T.search_items(tracker_con(), search_id):
        p = props.get(it["property_uid"])
        if p is None:  # property was deleted from tracker after the search
            p = {"property_uid": it["property_uid"], "input_address": it["input_address"],
                 "classification": None, "match_confidence": it["match_confidence"],
                 "match_note": "removed from saved properties"}
        rows.append({**p, "submitted_address": it["input_address"], "position": it["position"],
                     "duplicate_of": it["duplicate_of"]})
    return frame_from_rows(rows)


# --------------------------------------------------------------------------- filters
def is_retrofit(df: pd.DataFrame, min_age: int) -> pd.Series:
    reliable = df["Match confidence"].isin(list(C.RELIABLE_MATCHES))
    base = reliable & (df["Classification"] == C.CLS_SOLAR_NO_BATTERY) & (df["Solar"] == "Recorded")
    if min_age > 0:
        base &= df["Solar age"].fillna(-1) >= min_age
    return base


def filter_panel(df: pd.DataFrame, key: str, default_exclude_dnc: bool = False) -> pd.DataFrame:
    """Render filter widgets; returns filtered frame. All views (table + map) use the result."""
    if df.empty:
        return df
    with st.expander("Filters & sorting", expanded=False):
        c1, c2, c3 = st.columns(3)
        cls = c1.multiselect("Classification", C.CLASSIFICATIONS, key=f"{key}_cls")
        solar = c2.multiselect("Solar", ["Recorded", "Not found", "Uncertain"], key=f"{key}_solar")
        bat = c3.multiselect("Battery", ["Recorded", "Not found", "Uncertain"], key=f"{key}_bat")
        c1, c2, c3 = st.columns(3)
        solar_no_bat = c1.toggle("Solar with no battery record found", key=f"{key}_snb")
        retro = c2.toggle("Battery Retrofit Candidates", key=f"{key}_retro",
                          help="Reliably matched + historical PV install + no battery installation record + "
                               "no solar removal. Potential opportunity only — not eligibility or confirmed absence.")
        unmatched = c3.toggle("Unmatched / ambiguous only", key=f"{key}_unm")
        c1, c2, c3 = st.columns(3)
        min_age = c1.number_input("Minimum solar system age (years)", 0, 30, 0, key=f"{key}_minage")
        yrs = df["First solar year"].dropna()
        yr_range = None
        if not yrs.empty and yrs.min() < yrs.max():
            yr_range = c2.slider("First solar permit year", int(yrs.min()), int(yrs.max()),
                                 (int(yrs.min()), int(yrs.max())), key=f"{key}_yr")
        age_groups = c3.multiselect("Solar age group", ["10+ years old", "5–9 years old", "Less than 5 years old",
                                                        "Installation year unknown"], key=f"{key}_ageg")
        c1, c2, c3 = st.columns(3)
        pstat = c1.multiselect("Permit completion status", sorted(x for x in df["Permit status"].unique() if x),
                               key=f"{key}_pstat")
        conf = c2.multiselect("Match confidence", C.MATCH_LABELS, key=f"{key}_conf")
        contractors = sorted(x for x in df["Solar contractor"].unique() if x)
        contr = c3.multiselect("Solar contractor", contractors, key=f"{key}_contr")
        c1, c2, c3 = st.columns(3)
        canv = c1.multiselect("Canvassing status", C.CANVASS_STATUSES, key=f"{key}_canv")
        list_names = [l["name"] for l in T.lists(tracker_con())]
        lst = c2.multiselect("Property list", list_names, key=f"{key}_list")
        dnc = c3.toggle("Hide 'Do not contact'", value=default_exclude_dnc, key=f"{key}_dnc")
        text = st.text_input("Search address / notes / tags", key=f"{key}_q")
        c1, c2 = st.columns(2)
        sort = c1.selectbox("Sort by", ["Submitted order", "Solar age (oldest first)", "Solar age (newest first)",
                                        "Address", "First solar year", "Classification", "Last checked"],
                            key=f"{key}_sort")

    m = pd.Series(True, index=df.index)
    if cls:
        m &= df["Classification"].isin(cls)
    if solar:
        m &= df["Solar"].isin(solar)
    if bat:
        m &= df["Battery"].isin(bat)
    if solar_no_bat:
        m &= df["Classification"] == C.CLS_SOLAR_NO_BATTERY
    if retro:
        m &= is_retrofit(df, int(min_age))
    elif min_age:
        m &= df["Solar age"].fillna(-1) >= min_age
    if unmatched:
        m &= df["Match confidence"].isin([C.MATCH_NOT_FOUND, C.MATCH_AMBIGUOUS, C.MATCH_POSSIBLE])
    if yr_range and yr_range != (int(yrs.min()), int(yrs.max())):
        m &= df["First solar year"].between(*yr_range).fillna(False).astype(bool)
    if age_groups:
        m &= df["Age group"].isin(age_groups) | (
            ("Installation year unknown" in age_groups) & (df["Solar"] == "Recorded") & df["Solar age"].isna())
    if pstat:
        m &= df["Permit status"].isin(pstat)
    if conf:
        m &= df["Match confidence"].isin(conf)
    if contr:
        m &= df["Solar contractor"].isin(contr)
    if canv:
        m &= df["Canvass status"].isin(canv)
    if lst:
        m &= df["Lists"].apply(lambda s: any(n in [x.strip() for x in s.split(",")] for n in lst))
    if dnc:
        m &= df["Canvass status"] != "Do not contact"
    if text:
        t = text.lower()
        m &= (df["Address"].fillna("").str.lower().str.contains(t, regex=False)
              | df["Matched address"].fillna("").str.lower().str.contains(t, regex=False)
              | df["Notes"].fillna("").str.lower().str.contains(t, regex=False)
              | df["Tags"].fillna("").str.lower().str.contains(t, regex=False))
    out = df[m]
    if sort == "Solar age (oldest first)":
        out = out.sort_values("Solar age", ascending=False, na_position="last")
    elif sort == "Solar age (newest first)":
        out = out.sort_values("Solar age", ascending=True, na_position="last")
    elif sort == "Address":
        out = out.sort_values("Address")
    elif sort == "First solar year":
        out = out.sort_values("First solar year", na_position="last")
    elif sort == "Classification":
        out = out.sort_values("Classification")
    elif sort == "Last checked":
        out = out.sort_values("Last checked", ascending=False)
    return out


TABLE_COLUMNS = [" ", "#", "Address", "Matched address", "Solar", "Battery", "First solar year",
                 "Latest solar year", "Solar age", "Battery year", "Solar contractor", "Permit status",
                 "Match confidence", "Classification", "Canvass status", "Notes", "Tags", "Lists",
                 "Location", "Google Maps", "Apple Maps", "Date added", "Last checked", "Duplicate of #"]


def column_config():
    return {
        " ": st.column_config.TextColumn(" ", width=30, help="Colour = classification"),
        "#": st.column_config.NumberColumn("#", width=45, help="Submitted order"),
        "Google Maps": st.column_config.LinkColumn("Google Maps", display_text="Open", width=80),
        "Apple Maps": st.column_config.LinkColumn("Apple Maps", display_text="Open", width=80),
        "Solar age": st.column_config.NumberColumn("Solar age", help="Years since earliest relevant PV permit"),
        "First solar year": st.column_config.NumberColumn("First solar year", format="%d"),
        "Latest solar year": st.column_config.NumberColumn("Latest solar year", format="%d"),
        "Battery year": st.column_config.NumberColumn("Battery year", format="%d"),
        "Duplicate of #": st.column_config.NumberColumn("Duplicate of #", help="Same property submitted earlier in this list"),
    }


def style_table(df: pd.DataFrame):
    cols = [c for c in TABLE_COLUMNS if c in df.columns]
    view = df[cols]
    if len(view) > 3000:
        return view
    sel = st.session_state.get("selected_uid")
    uids = df["uid"].tolist()

    def row_style(row):
        bg = C.CLASS_BG.get(row.get("Classification"), "")
        is_sel = sel is not None and uids[view.index.get_loc(row.name)] == sel
        style = f"background-color: {'#fff59d' if is_sel else bg}"
        return [style] * len(row)

    return view.style.apply(row_style, axis=1)


def exports(df_all: pd.DataFrame, df_filtered: pd.DataFrame, key: str):
    cols = [c for c in ["#", "Address", "Matched address", "Match confidence", "Classification", "Solar", "Battery",
                        "First solar year", "Latest solar year", "Solar age", "Battery year", "Solar contractor",
                        "Permit status", "Review flags", "Match note", "Canvass status", "Notes", "Tags", "Lists",
                        "Manual solar", "Manual battery", "lat", "lon", "Location", "Coverage", "Date added",
                        "Last checked", "Duplicate of #"] if c in df_all.columns]

    def csv(d):
        d = d[cols].copy()
        d["Source coverage"] = f"Honolulu DPP permit records through {C.COVERAGE_END_LABEL}"
        return d.to_csv(index=False).encode("utf-8")

    c1, c2, c3, c4 = st.columns(4)
    c1.download_button("⬇ All results CSV", csv(df_all), f"{key}_all.csv", "text/csv", key=f"{key}_e1",
                       width="stretch")
    c2.download_button("⬇ Filtered CSV", csv(df_filtered), f"{key}_filtered.csv", "text/csv", key=f"{key}_e2",
                       width="stretch")
    snb = df_all[df_all["Classification"] == C.CLS_SOLAR_NO_BATTERY]
    c3.download_button("⬇ Solar, no battery record CSV", csv(snb), f"{key}_solar_no_battery.csv", "text/csv",
                       key=f"{key}_e3", width="stretch")
    un = df_all[df_all["Match confidence"].isin([C.MATCH_NOT_FOUND, C.MATCH_AMBIGUOUS, C.MATCH_POSSIBLE])]
    c4.download_button("⬇ Unmatched / ambiguous CSV", csv(un), f"{key}_unmatched.csv", "text/csv", key=f"{key}_e4",
                       width="stretch")


# --------------------------------------------------------------------------- permits table
def permits_frame(property_key: str) -> pd.DataFrame:
    rows = matcher().permits_for(property_key)
    out = []
    for p in rows:
        out.append({
            "Evidence": permit_tags(p),
            "Permit date": p["permit_date"],
            "Permit no.": p["permit_no"] or "(none)",
            "Application no.": p["app_no"],
            "Status": p["statusdescription"],
            "Status category": p["status_category"],
            "Proposed use (source text)": p["proposeduse"],
            "Other work (source text)": p["otherwork"],
            "PV flag": p["pv_flag"],
            "Solar flag": p["solar_flag"],
            "Permit type": p["permit_type"],
            "Structure": p["structurecode"],
            "Issued": p["issuedate"], "Created": p["createddate"], "Completed": p["completeddate"],
            "Contractor": p["contractor_name"],
            "TMK": p["tmk_raw"],
            "Address on record": p["address_raw"],
            "Job location on record": p["joblocation_raw"],
            "Linked via": p["link_source"] + (" (secondary — permit names another house)" if p["shared_link"] else ""),
            "Classification reason": p["reason"],
            "Rules / keywords": f"{p['rules']} | {p['keywords']}".strip(" |"),
            "objectid": p["objectid"],
        })
    return pd.DataFrame(out)


def show_permits(property_key: str, relevant_only_default: bool = True, key: str = "perm"):
    df = permits_frame(property_key)
    if df.empty:
        st.info("No permit records linked to this property.")
        return
    rel = df[df["Evidence"] != "not solar/battery"]
    only = st.toggle(f"Only solar/battery-relevant records ({len(rel)} of {len(df)})",
                     value=relevant_only_default and not rel.empty, key=f"{key}_only")
    st.dataframe(rel if only else df, hide_index=True, width="stretch")
    st.caption(f"Verify independently: [Honolulu DPP property search]({C.DPP_PROPERTY_SEARCH}) "
               f"(search by the TMK or address shown).")
