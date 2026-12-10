"""Sunrun Homes: every home whose solar permit was installed by one of YOUR_BRANDS (Sunrun, Vivint),
searchable by street / neighbourhood / ZIP, with a one-tap battery check against the City's DPP site.
Built for a phone while canvassing."""
from __future__ import annotations

import hashlib
import json
import html
import re
import urllib.parse

import folium
import pandas as pd
import streamlit as st
from branca.element import MacroElement, Template
from folium.plugins import LocateControl
from streamlit_folium import st_folium

from .. import buildings as B
from .. import checks as K
from .. import config as C
from .. import dpp
from .. import main_contractor as M
from .. import portal as P
from . import common as U
from . import fieldmap as F
from . import quick as Q

PAGE = 25          # homes per "Check next" tap
ALL_MAX = 400      # most homes one "Check all" tap works through (it goes 25 at a time)
MAP_MAX = 600      # most dots drawn on one map (phones slow down beyond this)
_ZIP_RE = re.compile(r"\b(96\d{3})\s*$")


def _town_area_zip(raw: str) -> tuple[str, str, str]:
    """'310 ANAPALAU ST Honolulu / Hawaii Kai 96825' -> ('HONOLULU', 'HAWAII KAI', '96825')."""
    from ..normalize import CITY_NAMES
    s = (raw or "").upper().strip()
    m = _ZIP_RE.search(s)
    z = m.group(1) if m else ""
    s = _ZIP_RE.sub("", s).strip()
    area = ""
    if "/" in s:
        s, _, area = s.partition("/")
        s, area = s.strip(), area.strip()
    town = next((c for c in CITY_NAMES if s.endswith(" " + c)), "")
    return town, area, z

CSS = """
<style>
.sr-row {display:flex; gap:.5rem; align-items:baseline; padding:.45rem .2rem; border-bottom:1px solid #eee;
         font-size:.95rem}
.sr-addr {font-weight:600}
.sr-meta {color:#666; font-size:.8rem}
.sr-tag {font-size:.75rem; padding:1px 7px; border-radius:10px; white-space:nowrap}
.sr-sunrun {background:#ffe0b2; color:#7a3e00}
.sr-vivint {background:#e1d5f7; color:#3f1d7a}
</style>
"""


def _brand_label(name: str) -> str:
    n = (name or "").upper()
    for b in C.YOUR_BRANDS:
        if b in n:
            return b.title()
    return name


@st.cache_data(show_spinner="Loading Sunrun / Vivint homes…")
def brand_homes(brands: tuple[str, ...], buildings_version: float = 0.0) -> pd.DataFrame:
    like = " OR ".join(["upper(p.contractor_name) LIKE ?"] * len(brands))
    # permits naming an electrician as well: contractor_name holds the electrician, the main contractor is the brand
    main = {int(k): v for k, v in M.load().items() if any(b in v.upper() for b in brands)}
    extra = f" OR p.objectid IN ({','.join('?' * len(main))})" if main else ""
    q = f"""
        SELECT pr.property_key, pr.display_address, pr.house, pr.street, pr.unit, pr.lat, pr.lon, pr.geo_status,
               COALESCE(NULLIF(pr.geo_tmk, ''), pr.tmks) AS tmk, pr.battery_status, pr.zip, pr.city,
               p.objectid, p.contractor_name, p.permit_date, p.address_raw
        FROM permits p
        JOIN permit_class k USING (objectid)
        JOIN property_permits pp USING (objectid)
        JOIN properties pr ON pr.property_key = pp.property_key
        WHERE k.pv_install = 1 AND pp.shared_link = 0
          AND p.status_category IN ('Completed (permit closed)', 'Issued — not finalized')
          AND ({like}{extra})"""
    df = pd.read_sql_query(q, U.permits_con(), params=[f"%{b}%" for b in brands] + list(main))
    if df.empty:
        return df
    df["contractor_name"] = df["objectid"].map(main).fillna(df["contractor_name"])
    df = df.sort_values("permit_date")
    g = df.groupby("property_key", sort=False)
    out = g.agg(display_address=("display_address", "first"), house=("house", "first"), street=("street", "first"),
                unit=("unit", "first"), lat=("lat", "first"), lon=("lon", "first"), geo_status=("geo_status", "first"),
                tmk=("tmk", "first"), battery_status=("battery_status", "first"), zip=("zip", "first"),
                city=("city", "first"), first_date=("permit_date", "first"), installer=("contractor_name", "last"),
                address_raw=("address_raw", "last")).reset_index()
    out["tmk"] = out["tmk"].fillna("").str.split(",").str[0]
    # parcels holding more than one home in the permit data (condos, multi-house lots)
    per_tmk = pd.read_sql_query("SELECT geo_tmk AS tmk, COUNT(*) AS n FROM properties WHERE geo_tmk != '' "
                                "GROUP BY geo_tmk", U.permits_con()).set_index("tmk")["n"]
    out["shared_parcel"] = (out["tmk"].map(per_tmk).fillna(1) > 1) | (out["unit"].fillna("") != "")
    # dots on the house, not the middle of the lot (see buildings.py); "lot" where we can't tell
    bl = B.load()
    n_lot = per_tmk.to_dict()
    pts = [B.house_point(bl.get(t, []), h, u or "", int(n_lot.get(t, 1)))
           for t, h, u in zip(out["tmk"], out["house"], out["unit"])]
    out["spot"] = ["house" if p else "lot" for p in pts]
    out["lat"] = [p[0] if p else la for p, la in zip(pts, out["lat"])]
    out["lon"] = [p[1] if p else lo for p, lo in zip(pts, out["lon"])]
    out["year"] = out["first_date"].fillna("").str[:4]
    out["brand"] = out["installer"].map(_brand_label)
    # area + ZIP from the DPP parcel address ("Honolulu / Hawaii Kai 96825")
    parts = pd.DataFrame(out["address_raw"].map(_town_area_zip).tolist(), columns=["t", "a", "z"], index=out.index)
    out["town"] = parts["t"]
    out["area"] = parts["a"]
    out["zip"] = out["zip"].where(out["zip"].fillna("") != "", parts["z"]).fillna("")
    out["town"] = out["town"].where(out["town"] != "", out["city"].fillna(""))
    out["sort_house"] = out["house"].map(lambda h: tuple(int(x) for x in re.findall(r"\d+", h)) or (0,))
    return out.drop(columns=["address_raw", "city"])


def _search(df: pd.DataFrame, q: str) -> pd.DataFrame:
    q = re.sub(r"[ʻ'‘’]", "", q.upper()).strip()
    if not q:
        return df.iloc[0:0]
    if re.fullmatch(r"96\d{3}", q):
        return df[df["zip"] == q]
    m = (df["street"].str.startswith(q) | df["area"].str.startswith(q) | df["town"].str.startswith(q)
         | df["display_address"].str.contains(re.escape(q), regex=True))
    return df[m]


def _status(property_key: str) -> str | None:
    """🔋 / ☀️ / ⚪ / ⚠️, else None (not known yet). A battery permit in the City's permit search wins (the old
    lot pages miss the newer permits); then a lot check (🔋 Check / saved); then the permit search's 'none found'."""
    ss = st.session_state
    if property_key in ss.setdefault("sr_new", {}):
        return "🔋"
    return ss.setdefault("sr_checked", {}).get(property_key) or ss.setdefault("sr_bulk", {}).get(property_key)


def _own_apps(r) -> set[str] | None:
    """On a shared parcel (condo units, several houses on one TMK) judge a home only by its own permits."""
    return Q.linked_apps(r.property_key) if r.shared_parcel else None


WORKERS = 4  # City permit pages fetched at once: fast, but gentle on the City's site


def _apply(r, permits_d: list[dict], url: str | None, at: str | None = None) -> None:
    """Colour one home from its lot's City permits (and remember its panels, page link and when it was read)."""
    ss = st.session_state
    if url:
        ss.setdefault("sr_urls", {})[r.tmk] = url
    if at:
        ss.setdefault("sr_at", {})[r.property_key] = at
    ps = [dpp.DPPPermit(**d) for d in permits_d]
    own = _own_apps(r)
    if own is not None:
        ps = [p for p in ps if p.application_no in own]
    ss.setdefault("sr_checked", {})[r.property_key] = (
        "🔋" if any(p.mentions_battery for p in ps) else "☀️" if any(p.mentions_pv for p in ps) else "⚪")
    # panels: the latest solar permit that states a count
    counts = [dpp.panel_count(p.description) for p in ps if p.mentions_pv and p.status != "Permit revoked"]
    counts = [c for c in counts if c]
    if counts:
        ss.setdefault("sr_panels", {})[r.property_key] = counts[-1]


def _restore(rows: pd.DataFrame) -> None:
    """Show earlier checks (this device's, or the other device's via sync) without asking the City again."""
    done = st.session_state.setdefault("sr_checked", {})
    force = st.session_state.setdefault("sr_force", set())
    todo = [r for r in rows.itertuples() if r.property_key not in done and r.tmk and r.tmk not in force]
    if not todo:
        return
    saved = K.get_many(r.tmk for r in todo)
    for r in todo:
        if r.tmk in saved:
            g = saved[r.tmk]
            _apply(r, g["permits"], g["url"], g["checked_at"])


@st.cache_data(show_spinner=False)
def _portal_pulled(version: float) -> str:
    return P.load().get("pulled", "")


def _portal_version() -> float:
    f = P.OUT if P.OUT.exists() else P.SHIPPED
    return f.stat().st_mtime if f.exists() else 0.0


def _linked_apps(keys: list[str] = (), tmks: list[str] = ()) -> dict[str, set[str]]:
    """Application numbers (A2021-04-0161) the open data ties to each home (keys) or to any home on each lot (tmks)."""
    from collections import defaultdict
    out, con = defaultdict(set), U.permits_con()
    for vals, sql in ((list(keys), "SELECT pp.property_key, p.app_no FROM property_permits pp JOIN permits p USING (objectid) "
                                   "WHERE pp.property_key IN ({})"),
                      (list(tmks), "SELECT pr.geo_tmk, p.app_no FROM properties pr JOIN property_permits pp USING (property_key) "
                                   "JOIN permits p USING (objectid) WHERE pr.geo_tmk IN ({})")):
        for i in range(0, len(vals), 500):
            part = vals[i:i + 500]
            for k, a in con.execute(sql.format(",".join("?" * len(part))), part):
                if a:
                    out[k].add(a)
    return out


@st.cache_data(show_spinner=False)
def _portal_status(_df: pd.DataFrame, version: float) -> tuple[dict, set]:
    """Every home's answer from the City's permit search: ({key: battery permits}, {keys with none found}).
    A permit belongs to a home when its TMK and house number match (or it's the lot's only home). On a lot with
    several homes, or for a condo unit, a permit that doesn't say which home is tied to one by its application
    number, through the open data's links; if it can't be tied to any home, the lot's homes stay for 🔋 Check."""
    idx = P.index() if version else {}
    if not idx:
        return {}, set()
    lot: dict[str, list[dict]] = {}
    for (t, _h), ps in idx.items():
        lot.setdefault(t, []).extend(ps)
    bat, none, hard = {}, set(), []
    for r in _df.itertuples():
        if not r.tmk:
            continue
        unit = bool(r.unit or "")
        if not unit:
            hit = P.match(idx, r.tmk, r.house, only_home_on_lot=not r.shared_parcel)
            if hit:
                bat[r.property_key] = hit
                continue
            if not (r.shared_parcel and idx.get((r.tmk, ""))):
                none.add(r.property_key)
                continue
        if not lot.get(r.tmk):  # condo unit, no battery permit anywhere on the lot
            none.add(r.property_key)
            continue
        hard.append(r)
    own = _linked_apps(keys=[r.property_key for r in hard])
    on_lot = _linked_apps(tmks=sorted({r.tmk for r in hard}))
    for r in hard:
        mine = [p for p in lot[r.tmk] if p["permit"] in own[r.property_key]]
        if mine:
            bat[r.property_key] = mine
            continue
        unit = bool(r.unit or "")
        unclear = [p for p in lot[r.tmk] if p["permit"] not in on_lot[r.tmk]
                   and (not p["house"] or (unit and p["house"] == P._house(r.house)))]
        if not unclear:
            none.add(r.property_key)
    return bat, none


def _portal(rows: pd.DataFrame, everyone: pd.DataFrame) -> None:
    """Fill in battery status from the City's permit search (all years, pulled ahead of time — see portal.py), so
    areas needn't be checked lot by lot: 🔋 battery permit / ☀️ none found; the few it can't settle stay grey."""
    bat, none = _portal_status(everyone, _portal_version())
    if not bat and not none:
        return
    ss = st.session_state
    new, bulk = ss.setdefault("sr_new", {}), ss.setdefault("sr_bulk", {})
    force = ss.get("sr_force", ())
    for r in rows.itertuples():
        k = r.property_key
        if k in new or k in bulk or r.tmk in force:
            continue
        if k in bat:
            new[k] = bat[k]
        elif k in none:
            bulk[k] = "☀️"


def _new_verdict(ps: list[dict]) -> str:
    p = ps[-1]
    when = p["issued"] or p["created"]
    return f"Battery permit {p['permit']} ({when})"


def _check(rows: pd.DataFrame, where=None):
    from concurrent.futures import ThreadPoolExecutor, as_completed
    done = st.session_state.setdefault("sr_checked", {})
    force = st.session_state.setdefault("sr_force", set())
    todo = [r for r in rows.itertuples() if r.property_key not in done]
    if not todo:
        return
    for r in todo:
        if not r.tmk:
            done[r.property_key] = "⚠️"
    tmks = sorted({r.tmk for r in todo if r.tmk})  # condo units share one lot: fetch it once
    bar = (where or st).progress(0.0, text="Reading City permit descriptions…")
    got: dict[str, tuple[list[dict], str] | None] = {}
    known = {t: g["url"] for t, g in K.get_many(tmks).items() if g.get("url")}  # re-check: skip the search
    fresh = []

    def fetch(tmk):  # always a fresh read of permits + current owners; saved so the area needn't be checked again
        permits, url, owners = dpp.fetch_lot(tmk, known.get(tmk))
        permits_d = [p.__dict__ for p in permits]
        fresh.append((tmk, permits_d, url, owners))
        return permits_d, url

    with ThreadPoolExecutor(WORKERS) as pool:
        futs = {pool.submit(fetch, t): t for t in tmks}
        for i, f in enumerate(as_completed(futs)):
            try:
                got[futs[f]] = f.result()
            except Exception:
                got[futs[f]] = None
            bar.progress((i + 1) / len(tmks), text=f"Checked {i + 1} of {len(tmks)}")
    bar.empty()
    K.put_many(fresh)
    if force & set(tmks):  # re-checked lots: drop the copies held in memory
        force -= set(tmks)
        _card.clear()
        Q._dpp_owners.clear()

    now = K._now()
    for r in todo:
        if not r.tmk:
            continue
        if got.get(r.tmk) is None:
            done[r.property_key] = "⚠️"
            continue
        _apply(r, *got[r.tmk], now)


def _pitch(r, with_status: bool = True) -> str:
    """One line to open with at the door: brand, install year, panels, age, battery."""
    from datetime import date
    s = _status(r.property_key)
    bits = [f"{r.brand} {r.year}" if r.year else r.brand]
    n = st.session_state.get("sr_panels", {}).get(r.property_key)
    if n:
        bits.append(f"{n} panels")
    if r.year and r.year.isdigit():
        age = date.today().year - int(r.year)
        bits.append(f"{age} yr{'s' if age != 1 else ''} old")
    if with_status:
        bits.append({"🔋": "battery on record", "☀️": "no battery on record", "⚪": "no solar wording on DPP",
                     "⚠️": "couldn't read DPP"}.get(s, "battery not checked yet"))
    return " · ".join(bits)


def _walk_order(rows: pd.DataFrame, start_key: str) -> pd.DataFrame:
    """Greedy nearest-neighbour walking order from the chosen home (straight-line distance).
    Homes without coordinates go last, in house-number order."""
    import math
    pts = rows.dropna(subset=["lat", "lon"])
    rest = rows[rows["lat"].isna()]
    if pts.empty or start_key not in set(pts["property_key"]):
        return rows
    left = {r.property_key: (r.lat, r.lon) for r in pts.itertuples()}
    order = [start_key]
    cur = left.pop(start_key)
    k = math.cos(math.radians(cur[0]))
    while left:
        nxt = min(left, key=lambda q: (left[q][0] - cur[0]) ** 2 + ((left[q][1] - cur[1]) * k) ** 2)
        order.append(nxt)
        cur = left.pop(nxt)
    pts = pts.set_index("property_key").loc[order].reset_index()
    return pd.concat([pts, rest], ignore_index=True)


def _maps_link(r) -> str:
    # The address, not our dot: dots are lot centers, Maps knows where the house is.
    return "https://www.google.com/maps/dir/?api=1&destination=" + urllib.parse.quote(f"{r.display_address}, HI")


RADII = {"¼ mi": 0.25, "½ mi": 0.5, "1 mi": 1.0, "2 mi": 2.0}


def _center(addr: str) -> tuple[float, float, str] | None:
    """Coordinates for any Oahu address in the permit data (not just Sunrun homes). If that exact house isn't
    there, the nearest house number on the same street is used."""
    from ..normalize import parse_address
    r = U.matcher().match_one(addr)
    p = r.property or {}
    if p.get("lat") is not None and not pd.isna(p.get("lat")):
        return float(p["lat"]), float(p["lon"]), p.get("display_address") or addr
    a = parse_address(addr)
    if not a.valid:
        return None
    rows = U.permits_con().execute(
        "SELECT house, lat, lon, display_address FROM properties WHERE street=? AND lat IS NOT NULL",
        (a.street,)).fetchall()
    if not rows:
        return None
    num = lambda h: int(re.sub(r"\D", "", h.split("-")[-1] if "-" in h else h) or 0)  # noqa: E731
    want = num(a.house.rsplit("-", 1)[0] if re.search(r"-[A-Z]$", a.house) else a.house)
    pre = a.house.split("-")[0] if re.match(r"^\d{1,3}-\d", a.house) else None
    cand = [r for r in rows if not pre or r[0].startswith(pre + "-")] or rows
    h, lat, lon, disp = min(cand, key=lambda r: abs(num(r[0]) - want))
    return lat, lon, f"near {disp}"


def _streets_like(q: str) -> list[str]:
    """Street names (as stored) matching a typed street with no house number, e.g. 'Hakeakea' or 'hakeakea st'."""
    from ..normalize import normalize_street
    q = normalize_street(re.sub(r"[ʻ'‘’]", "", q.upper()))
    con = U.permits_con()
    exact = con.execute("SELECT 1 FROM properties WHERE street=? AND lat IS NOT NULL LIMIT 1", (q,)).fetchone()
    if exact:
        return [q]
    names = [r[0] for r in con.execute(
        "SELECT street FROM properties WHERE street LIKE ? AND lat IS NOT NULL GROUP BY street ORDER BY COUNT(*) DESC",
        (q + "%",)).fetchall()]
    return [n for n in names if not re.search(r"\d", n)] or names  # drop garbled entries like "HAWAII KAI DR 6584 ..."


def _street_points(street: str):
    import numpy as np
    pts = U.permits_con().execute("SELECT lat, lon FROM properties WHERE street=? AND lat IS NOT NULL",
                                  (street,)).fetchall()
    return np.array(pts, dtype=float)


def _dist_to_points(lat, lon, anchor) -> "np.ndarray":
    """Miles from each (lat, lon) to the nearest anchor point (one point for an address or map tap, every
    lot on the street for a street)."""
    import numpy as np
    best = np.full(len(lat), np.inf)
    for a_lat, a_lon in anchor:
        best = np.minimum(best, _miles(lat, lon, a_lat, a_lon))
    return best


def _jump():
    """Typed address/street on the tap-map screen: move the pin there (a street jumps to its middle house)."""
    q = st.session_state.get("sr_jump", "").strip()
    st.session_state["sr_jump_err"] = ""
    if not q:
        return
    if re.match(r"^\s*\d", q):
        ctr = _center(q)
        if ctr:
            st.session_state["sr_pt"] = (round(ctr[0], 6), round(ctr[1], 6))
            return
    else:
        streets = _streets_like(q)
        if streets:
            pts = _street_points(streets[0])
            if len(pts):
                # the house closest to the street's average position, so the pin lands on the street
                mid = pts[((pts - pts.mean(axis=0)) ** 2).sum(axis=1).argmin()]
                st.session_state["sr_pt"] = (round(float(mid[0]), 6), round(float(mid[1]), 6))
                return
    st.session_state["sr_jump_err"] = "Couldn't find that on the map. Check the spelling, or just tap the map."


@st.cache_data(show_spinner=False)
def _all_dots(_df: pd.DataFrame, version: float) -> list[tuple]:
    """Every placed home as (lat, lon, 0 no battery / 1 battery / 2 not settled, key), for the overview on the tap map."""
    bat, none = _portal_status(_df, version)
    g = _df.dropna(subset=["lat", "lon"])
    return [(round(a, 5), round(o, 5), 1 if k in bat else 0 if k in none else 2, k)
            for a, o, k in zip(g["lat"], g["lon"], g["property_key"])]


@st.cache_data(ttl=20, show_spinner=False)
def _marks(sync: dict) -> dict:
    """key -> door-knock outcome (done / nothome / noint), from the synced table."""
    import json
    import urllib.request
    req = urllib.request.Request(sync["url"] + "/rest/v1/saved_homes?select=key,status&status=in.(done,nothome,noint)",
                                 headers={"apikey": sync["key"], "Authorization": "Bearer " + sync["key"]})
    with urllib.request.urlopen(req, timeout=20) as r:
        return {x["key"]: x["status"] for x in json.loads(r.read())}


_MARK_CODE = {"done": 3, "nothome": 4, "noint": 5}


def _dots_json(df: pd.DataFrame) -> str:
    """The overview dots, with no-battery homes already knocked on in their outcome's color (as on the area map)."""
    import json
    marks = {}
    if sync := _sync():
        try:
            marks = _marks(sync)
        except Exception:
            pass
    dots = [[a, o, _MARK_CODE.get(marks.get(k), 0) if c == 0 else c] for a, o, c, k in _all_dots(df, _portal_version())]
    dots.sort(key=lambda d: (1, 2, 3, 5, 4, 0).index(d[2]))  # green (still to knock) on top, then not home
    return json.dumps(dots, separators=(",", ":"))


class _Dots(MacroElement):
    """All the homes as small dots, drawn on one canvas (fast with thousands); taps go through to the map."""
    _template = Template("""{% macro script(this, kwargs) %}
    (function () {
      var r = L.canvas({padding: .5}), c = {{ this.colors }}, d = {{ this.data }};
      for (var i = 0; i < d.length; i++)
        L.circleMarker([d[i][0], d[i][1]], {renderer: r, radius: 3.5, weight: 1, color: "#fff", fillColor: c[d[i][2]],
                       fillOpacity: .9, interactive: false}).addTo({{ this._parent.get_name() }});
    })();
    {% endmacro %}""")

    def __init__(self, data: str):
        super().__init__()
        self.data = data
        self.colors = json.dumps([F.STATUSES[k][0] for k in ("nobat", "bat", "todo", "done", "nothome", "noint")])


def _pick_on_map(rad_mi: float, df: pd.DataFrame):
    """A map with every home on it, to tap the search center on. Returns (lat, lon) of the last tap, or None."""
    pt = st.session_state.get("sr_pt")
    zoom = (13 if rad_mi > 1 else 14) if pt else 10  # fixed zoom: a bigger radius shows as a bigger circle
    m = folium.Map(location=list(pt) if pt else [21.45, -157.98], zoom_start=zoom,
                   tiles="OpenStreetMap", control_scale=True)
    if pt:
        folium.Circle(pt, radius=rad_mi * 1609.34, color="#ff8f00", weight=2, fill=True, fill_opacity=.08).add_to(m)
        folium.Marker(pt, icon=folium.Icon(color="orange", icon="star")).add_to(m)
    _Dots(_dots_json(df)).add_to(m)
    LocateControl(auto_start=False, flyTo=True, keepCurrentZoomLevel=False,
                  strings={"title": "Show my location"}).add_to(m)
    out = st_folium(m, height=420, use_container_width=True, returned_objects=["last_clicked"],
                     key=f"sr_pick_{rad_mi}_{pt}")  # new key = redraw when the radius or spot changes
    click = (out or {}).get("last_clicked")
    if click:
        new = (round(click["lat"], 6), round(click["lng"], 6))
        if new != pt:
            st.session_state["sr_pt"] = new
            st.rerun()
    return st.session_state.get("sr_pt")


def _miles(lat, lon, lat0, lon0):
    import numpy as np
    la1, lo1, la2, lo2 = map(np.radians, (lat, lon, lat0, lon0))
    h = np.sin((la2 - la1) / 2) ** 2 + np.cos(la1) * np.cos(la2) * np.sin((lo2 - lo1) / 2) ** 2
    return 3958.8 * 2 * np.arcsin(np.sqrt(h))


@st.cache_data(ttl=24 * 3600, show_spinner=False)
def _card(tmk: str, own: tuple[str, ...] | None) -> dict | None:
    g = K.get_many([tmk]).get(tmk)
    if g:
        permits_d, url = g["permits"], g["url"]
    else:
        try:
            permits_d, url = Q._dpp_by_tmk(tmk)
        except Exception:
            return None
    return Q.build_card(permits_d, url, set(own) if own is not None else None)


def _sync() -> dict | None:
    """Supabase project for syncing Knocked marks and saved checks between devices (SUPABASE_URL + SUPABASE_KEY, from the
    environment or Streamlit secrets). None = each browser keeps its own list."""
    import os
    def get(k):
        v = os.environ.get(k, "")
        if not v:
            try:
                v = str(st.secrets.get(k, ""))
            except Exception:
                v = ""
        return v.strip()
    url, key = get("SUPABASE_URL").rstrip("/"), get("SUPABASE_KEY")
    return {"url": url, "key": key} if url and key else None


MODES = ["Radius", "Area", "📅 Visits"]
HOWS = ["👆 Tap map", "📍 Where I am", "Address / street"]

# The phone's location, from the browser (it asks once for permission). Sends {lat, lon, acc, n} or {err, n}, where n
# is the ask number, so 🔄 Update my location (n + 1) asks again and an old answer isn't mistaken for a new one.
_GEO_JS = """
export default function({ data, setStateValue }) {
  const n = data.ask;
  if (window.__oslGeoAsked === n) return;
  window.__oslGeoAsked = n;
  if (!navigator.geolocation) return setStateValue("pos", {err: "unavailable", n});
  navigator.geolocation.getCurrentPosition(
    p => setStateValue("pos", {lat: p.coords.latitude, lon: p.coords.longitude, acc: p.coords.accuracy, n}),
    e => setStateValue("pos", {err: e.code === 1 ? "denied" : "unavailable", n}),
    {enableHighAccuracy: true, timeout: 15000, maximumAge: 20000});
}
"""
_GEO = st.components.v2.component("osl_where_am_i", js=_GEO_JS)


def _where_am_i() -> tuple | str | None:
    """(lat, lon) of the phone; "denied"/"unavailable"; or None while the browser is still answering."""
    ss = st.session_state
    ask = ss.setdefault("sr_ask", 1)
    r = _GEO(key="sr_geo", data={"ask": ask}, on_pos_change=lambda: None)
    pos = getattr(r, "pos", None) or {}
    if pos.get("n") != ask:
        return None
    return pos["err"] if "err" in pos else (round(pos["lat"], 6), round(pos["lon"], 6))
_URL = {"m": ("sr_mode", MODES), "q": ("sr_q", None), "how": ("sr_how", HOWS), "r": ("sr_rad", list(RADII)),
        "c": ("sr_center", None)}


def _from_url() -> None:
    """A phone reloads the page when you come back to it after a while: put the search back from the address bar."""
    ss, qp = st.session_state, st.query_params
    if ss.get("sr_url_read"):
        return
    ss["sr_url_read"] = True
    for p, (k, ok) in _URL.items():
        v = qp.get(p)
        if v and k not in ss and (ok is None or v in ok):
            ss[k] = v
    if (pt := qp.get("pt")) and "sr_pt" not in ss:
        try:
            la, lo = (float(x) for x in pt.split(","))
            ss["sr_pt"] = (la, lo)
        except ValueError:
            pass
    mode = ss.get("sr_mode") or "Radius"
    if (o := qp.get("o")) in (["Nearest", "Walking route"] if mode == "Radius" else ["House #", "Walking route"]):
        ss.setdefault(f"sr_order_{mode}", o)


def _to_url() -> None:
    """Keep the current search in the address bar (no page reload), so _from_url can bring it back."""
    ss = st.session_state
    want = {p: str(ss[k]) for p, (k, _) in _URL.items() if ss.get(k)}
    if ss.get("sr_pt"):
        want["pt"] = f"{ss['sr_pt'][0]},{ss['sr_pt'][1]}"
    if o := ss.get(f"sr_order_{ss.get('sr_mode') or 'Radius'}"):
        want["o"] = o
    have = {p: st.query_params.get(p) for p in [*_URL, "pt", "o"] if st.query_params.get(p)}
    if want != have:
        for p in have.keys() - want.keys():
            del st.query_params[p]
        st.query_params.update(want)


def _default(key: str, value: str) -> dict:
    """A widget's default, unless the address bar already set its value (Streamlit warns if both are given)."""
    return {} if key in st.session_state else {"default": value}


def brand_page():
    _from_url()
    _to_url()
    st.markdown(Q.CSS + CSS, unsafe_allow_html=True)
    st.markdown("### ⭐ " + " / ".join(b.title() for b in C.YOUR_BRANDS) + " Homes")
    df = brand_homes(tuple(C.YOUR_BRANDS), B.version())
    K.configure(_sync())
    mode = st.segmented_control("Search by", MODES, key="sr_mode", **_default("sr_mode", "Radius"),
                                label_visibility="collapsed")
    if mode == "📅 Visits":
        _visits_view()
        return
    me = None  # the phone's spot, when searching around it
    if mode == "Radius":
        how = st.segmented_control("Center", HOWS, key="sr_how",
                                   **_default("sr_how", "👆 Tap map"), label_visibility="collapsed")
        rad = st.segmented_control("Radius", list(RADII), key="sr_rad", **_default("sr_rad", "½ mi"), label_visibility="collapsed")
        rad_mi = RADII[rad or "½ mi"]
        pts = df.dropna(subset=["lat", "lon"]).copy()
        if how == "📍 Where I am":
            here = _where_am_i()
            c1, c2 = st.columns([3, 2], vertical_alignment="center")
            if c2.button("🔄 Update my location", width="stretch"):
                st.session_state["sr_ask"] += 1
                st.rerun()
            if here is None:
                c1.info("📍 Finding where you are… allow location if your phone asks.")
                return
            if isinstance(here, str):
                c1.warning("Couldn't get your location" + (" — location is blocked for this site. Allow it in the "
                           "browser's site settings (on a phone this needs the https link), then 🔄 Update."
                           if here == "denied" else ". Try 🔄 Update, or type an address instead."))
                return
            me, anchor, where = here, [here], "where you are"
            c1.caption("Walked on? Tap 🔄 Update my location for the homes around you now.")
        elif how == "👆 Tap map":
            st.text_input("Jump to", key="sr_jump", on_change=_jump, label_visibility="collapsed",
                          placeholder="Address or street to jump to (optional)")
            if st.session_state.get("sr_jump_err"):
                st.warning(st.session_state["sr_jump_err"])
            st.caption("🟢 no battery · 🔴 battery · grey not settled · teal knocked · 🟠 not home · 🟤 not "
                       "interested. Tap where you want to knock to list the "
                       "homes around it below; 📍 (top-left) jumps to where you are.")
            pt = _pick_on_map(rad_mi, df)
            if not pt:
                return
            anchor, where = [pt], "the map pin"
        else:
            cq = st.text_input("Center", key="sr_center", label_visibility="collapsed",
                               placeholder="Address or just a street — e.g. 87-890 Hakeakea St, or Hakeakea")
            if not cq.strip():
                st.caption("Type an address, or only a street name to cover the whole street plus the homes "
                           "around it. Lists every Sunrun/Vivint home within that distance, nearest first.")
                return
            if re.match(r"^\s*\d", cq):
                ctr = _center(cq)
                if not ctr:
                    st.warning("Couldn't place that address on the map. Try just the street name.")
                    return
                anchor, where = [ctr[:2]], ctr[2]
            else:
                streets = _streets_like(cq)
                if not streets:
                    st.warning("No street by that name in the permit data. Check the spelling.")
                    return
                street = streets[0] if len(streets) == 1 else st.selectbox("Street", streets, key="sr_cstreet")
                anchor, where = _street_points(street), f"all of {street}"
        pts["dist"] = _dist_to_points(pts["lat"].to_numpy(), pts["lon"].to_numpy(), anchor)
        hits = pts[pts["dist"] <= rad_mi].sort_values("dist")
        st.caption(f"Within {rad or '½ mi'} of {where}"
                   + (" (that exact house isn't in the permit data)" if where.startswith("near") else ""))
    else:
        q = st.text_input("Area", key="sr_q", label_visibility="collapsed",
                          placeholder="Street, neighborhood or ZIP — e.g. Hakeakea, Hawaii Kai, 96792")
        if not q.strip():
            st.caption(f"{len(df):,} homes on Oahu have a solar permit installed by "
                       + " or ".join(b.title() for b in C.YOUR_BRANDS)
                       + " (City permit records 2005 – Jun 2025). Search an area, or switch to Radius.")
            return
        hits = _search(df, q)
        streets = hits["street"].value_counts()
        if len(streets) > 1:
            pick = st.selectbox("Street", ["All streets"] + list(streets.index), key="sr_street",
                                format_func=lambda s: s if s == "All streets" else f"{s} ({streets[s]})")
            if pick != "All streets":
                hits = hits[hits["street"] == pick]
        hits = hits.sort_values(["street", "sort_house", "unit"])
    if hits.empty:
        st.warning("No " + "/".join(b.title() for b in C.YOUR_BRANDS) + " homes "
                   + (f"within {rad or '½ mi'} of where you are. Pick a bigger radius, or type an address."
                      if me else "found there."))
        return

    geo = hits.dropna(subset=["lat", "lon"])
    bounds = ([[geo.lat.min(), geo.lon.min()], [geo.lat.max(), geo.lon.max()]] if len(geo) else None)
    order = st.segmented_control("Order", ["Nearest" if mode == "Radius" else "House #", "Walking route"],
                                 key=f"sr_order_{mode}", **_default(f"sr_order_{mode}", "Nearest" if mode == "Radius" else "House #"),
                                 label_visibility="collapsed")
    if order == "Walking route" and len(hits):
        opts = list(hits["property_key"])
        labels = dict(zip(hits["property_key"], hits["display_address"]))
        start = st.selectbox("I'm at / starting from", opts, key="sr_start", format_func=lambda k: labels[k])
        hits = _walk_order(hits, start)

    _restore(hits)
    _portal(hits, df)
    pending = hits[hits["property_key"].map(lambda k: _status(k) is None)]
    nxt = pending.head(PAGE)
    st.caption(f"{len(hits):,} homes · {len(pending):,} not checked yet"
               + (f" · showing the first {MAP_MAX:,}" if len(hits) > MAP_MAX else ""))
    pulled = _portal_pulled(_portal_version())
    if pulled:
        keys = hits["property_key"]
        n_new = sum(k in st.session_state.get("sr_new", {}) for k in keys)
        n_none = sum(st.session_state.get("sr_bulk", {}).get(k) == "☀️" for k in keys)
        st.caption(f"🔋 Filled in from the City's permit search (all years, pulled {pulled[:10]}): "
                   f"{n_new:,} with a battery permit · {n_none:,} with none found.")
    ss = st.session_state
    area = hashlib.md5("|".join(sorted(hits["property_key"])).encode()).hexdigest()[:12]
    auto = ss.get("sr_auto")
    if auto and (auto["area"] != area or not len(nxt) or auto["left"] <= 0):
        auto = ss["sr_auto"] = None  # finished, or the search changed
    if auto:
        go = True
        st.info(f"⏩ Checking all… {len(pending):,} left. The map fills in as each batch of {PAGE} finishes.")
        if st.button("⏹ Stop", width="stretch"):
            ss["sr_auto"] = None
            st.rerun()
    elif not len(pending):
        go = False
    else:
        st.caption(f"⚪ {len(pending):,} grey home{'s' if len(pending) != 1 else ''} the permit search can't settle — "
                   "condo units, or a lot with more than one house where the permit doesn't say which. "
                   "Check reads their lot pages on the City's site.")
        b1, b2 = st.columns(2) if len(pending) > PAGE else (st.container(), None)
        go = b1.button(f"🔋 Check next {len(nxt)}" + (" (nearest first)" if order == "Nearest" else ""),
                       width="stretch")
        n_all = min(len(pending), ALL_MAX)
        if b2 and b2.button(f"⏩ Check all {n_all:,}" if n_all == len(pending) else f"⏩ Check next {n_all:,}",
                            width="stretch", help=f"Keeps checking {PAGE} at a time until done; ⏹ Stop any time"):
            ss["sr_auto"] = {"area": area, "left": n_all}
            st.rerun()
    at = st.session_state.get("sr_at", {})
    seen = [at[k] for k in hits["property_key"] if k in at]
    chk, blk = st.session_state.get("sr_checked", {}), st.session_state.get("sr_bulk", {})
    n_search = sum(k in blk and k not in chk for k in hits["property_key"])
    if seen or n_search:
        c1, c2 = st.columns([3, 1], vertical_alignment="center")
        c1.caption((f"💾 {len(seen):,} checked result{'s' if len(seen) != 1 else ''} saved (oldest: "
                    f"{_ago(min(seen))}), so they show next time without checking again. " if seen else "")
                   + (f"{n_search:,} known from the City's permit search only — 🔄 Re-check reads their lot pages "
                      "(and owners)." if n_search else ""))
        if c2.button("🔄 Re-check", width="stretch", help="Forget the saved results for these homes and "
                     "read the City's site again (25 at a time, with the Check button)"):
            ss = st.session_state
            keys = set(hits["property_key"])
            ss["sr_force"] = ss.setdefault("sr_force", set()) | {t for t in hits["tmk"] if t}
            for d in ("sr_checked", "sr_at", "sr_panels", "sr_bulk"):
                for k in keys & set(ss.get(d, {})):
                    del ss[d][k]
            st.rerun()
    if ss.pop("sr_auto_err", False):
        st.warning("Stopped checking: the City's site didn't answer for a whole batch. Try again in a few minutes.")
    progress = st.empty()  # the check runs after the map is drawn, so the map stays on screen meanwhile

    shown = hits.head(MAP_MAX)
    sig = hashlib.md5(("|".join(shown["property_key"]) + str(order)).encode()).hexdigest()[:12]
    F.render([_home_dict(r, "dist" in shown.columns) for r in shown.itertuples()], bounds,
             route=order == "Walking route", sig=sig, sync=_sync(), me=me)
    st.caption("Tap a home to find its dot; tap a dot to find the home. Dots sit on the house (City building "
               "map); where it couldn't be pinned down the label says \"lot center\". "
               "🧭 Go uses the street address. Homes whose permit lists only a subcontractor instead of "
               + "/".join(b.title() for b in C.YOUR_BRANDS) + " aren't listed.")
    if go:
        _check(nxt, progress)
        if auto:
            res = [_status(k) for k in nxt["property_key"]]
            auto["left"] -= len(nxt)
            if res and all(r == "⚠️" for r in res):  # the City's site isn't answering: don't keep hammering it
                ss["sr_auto"] = None
                ss["sr_auto_err"] = True
        st.rerun()


@st.cache_data(ttl=20, show_spinner=False)
def _visit_rows(sync: dict) -> list[dict]:
    """Homes with a door-knock logged (✓ Knocked / 🚪 Not home / ✋ Not interested), from the synced table."""
    import json
    import urllib.request
    req = urllib.request.Request(sync["url"] + "/rest/v1/saved_homes?select=key,status,data&data->visits=not.is.null",
                                 headers={"apikey": sync["key"], "Authorization": "Bearer " + sync["key"]})
    with urllib.request.urlopen(req, timeout=20) as r:
        return json.loads(r.read())


def _visits_view(arcadia: bool = False) -> None:
    """Door-knock history by day: Oahu homes, or with arcadia=True the Arcadia ones (keys "arc:…", local time there)."""
    from collections import Counter, defaultdict
    from datetime import date, datetime
    from zoneinfo import ZoneInfo
    sync = _sync()
    if not sync:
        st.info("The visit history needs the phone/laptop sync (Supabase), which the hosted app has. "
                "Here, ✓ Knocked / 🚪 Not home / ✋ Not interested still show on the map.")
        return
    c1, c2 = st.columns([4, 1], vertical_alignment="center")
    if c2.button("🔄 Refresh", width="stretch"):
        _visit_rows.clear()
    try:
        rows = [r for r in _visit_rows(sync) if r["key"].startswith("arc:") == arcadia and r["data"].get("visits")]
    except Exception:
        st.warning("Couldn't reach the sync just now. Try 🔄 Refresh in a moment.")
        return
    hi = ZoneInfo("America/Los_Angeles" if arcadia else "Pacific/Honolulu")
    day_of = lambda iso: datetime.fromisoformat(iso.replace("Z", "+00:00")).astimezone(hi).date()
    by_day: dict = defaultdict(dict)  # day -> {key: that day's last outcome}
    for r in rows:
        for v in r["data"]["visits"]:
            by_day[day_of(v["at"]).isoformat()][r["key"]] = v["o"]
    words = {"done": "knocked", "nothome": "not home", "noint": "not interested"}
    come_back = [r for r in rows if r["status"] == "nothome"]
    opts = ["back"] + sorted(by_day, reverse=True)
    def label(o):
        if o == "back":
            return f"🚪 Come back — not home last time ({len(come_back)})"
        n, d = Counter(by_day[o].values()), date.fromisoformat(o)
        return (f"{d:%a %b} {d.day} — {len(by_day[o])} door{'s' if len(by_day[o]) != 1 else ''} ("
                + ", ".join(f"{n[k]} {w}" for k, w in words.items() if n[k]) + ")")
    pick = c1.selectbox("Day", opts, format_func=label, label_visibility="collapsed",
                     key="ar_vday" if arcadia else "sr_vday")
    if not rows:
        st.caption("Nothing logged yet. On the " + ("map" if arcadia else "Area or Radius map") + ", tap ✓ Knocked, 🚪 Not home or ✋ Not interested "
                   "on a home; each tap is kept here by day.")
        return
    pick_rows = come_back if pick == "back" else [r for r in rows if r["key"] in by_day[pick]]
    homes = [{**r["data"], "key": r["key"], "status": r["status"], "dist": ""} for r in pick_rows]
    homes.sort(key=lambda h: h["visits"][-1]["at"])
    geo = [h for h in homes if h.get("lat") is not None]
    bounds = ([[min(h["lat"] for h in geo), min(h["lon"] for h in geo)],
               [max(h["lat"] for h in geo), max(h["lon"] for h in geo)]] if geo else None)
    st.caption("In the order you visited. Dot colors: teal knocked, orange not home, brown not interested. "
               "Change a home's outcome right here; tapping the same button again takes it back.")
    F.render(homes, bounds, route=False, sig=f"visits-{'arc-' if arcadia else ''}{pick}", sync=sync,
             place="Arcadia, CA" if arcadia else "HI")


def _ago(iso: str) -> str:
    from datetime import datetime, timezone
    try:
        d = (datetime.now(timezone.utc) - datetime.fromisoformat(iso)).days
    except ValueError:
        return "earlier"
    return "today" if d < 1 else "yesterday" if d < 2 else f"{d} days ago"


def _home_dict(r, has_dist: bool) -> dict:
    """One home for the map + list component."""
    s = _status(r.property_key)
    place = (r.area or r.town).title()
    c = None
    new = st.session_state.get("sr_new", {}).get(r.property_key)
    if r.tmk and r.property_key in st.session_state.get("sr_checked", {}):  # lot checked: its saved permits
        own = _own_apps(r)
        c = _card(r.tmk, tuple(sorted(own)) if own is not None else None)
    url = (c or {}).get("url") or st.session_state.get("sr_urls", {}).get(r.tmk)
    return {
        "key": r.property_key, "addr": r.display_address,
        "lat": None if pd.isna(r.lat) else float(r.lat), "lon": None if pd.isna(r.lon) else float(r.lon),
        "status": F.EMOJI_TO_STATUS.get(s, "err"),
        "spot": getattr(r, "spot", "lot"),
        "meta": _pitch(r, with_status=False) + (f" · {place}" if place else ""),
        "verdict": (_new_verdict(new) if new else c["verdict"] if c else
                    f"No battery permit found in the City's permit search ({_portal_pulled(_portal_version())[:10]})"
                    if s == "☀️" else None),
        **dict(zip(("owner", "owner_note"), Q.who(c, r.house, bool(r.shared_parcel)) if c and s != "🔋" else ("", ""))),
        "dist": f"{r.dist:.2f} mi" if has_dist and pd.notna(getattr(r, "dist", None)) else "",
        "go": _maps_link(r),
        "city": (F.city_button(url) if url else
                 f'<a href="/?a={urllib.parse.quote(r.display_address)}" target="_blank">🏛 Look up</a>'),
        "details": ("".join(f"<div>🔋 {html.escape(p['permit'])} · {html.escape(p['created'])} · "
                            f"{html.escape(p['status'])} — {html.escape(p['desc'][:200])}</div>" for p in new or [])
                    + (c["lines"] if c else "")),  # all other permits: 🏛 City
    }
