"""Folium map for properties (marker clustering, legend, draw selection, basemaps)."""
from __future__ import annotations

import html
import math

import folium
import pandas as pd
import streamlit as st
from branca.element import MacroElement, Template
from folium.plugins import Draw, Fullscreen, LocateControl, MarkerCluster
from streamlit_folium import st_folium

from .. import config as C

OAHU_CENTER = (21.46, -157.98)

# Marker fill = permit classification; outline = canvassing status (independent).
STATUS_OUTLINE = {
    "Not visited": ("#ffffff", 1.5, None),
    "No answer": ("#fbc02d", 3, None),
    "Not interested": ("#5d4037", 3, "4 3"),
    "Interested": ("#00c853", 3.5, None),
    "Bill collected": ("#00bfa5", 3.5, None),
    "Appointment scheduled": ("#d50000", 3.5, None),
    "Follow-up needed": ("#ff6d00", 3, "4 3"),
    "Existing battery confirmed": ("#0d47a1", 3, "2 2"),
    "No solar confirmed": ("#424242", 3, "2 2"),
    "Closed": ("#000000", 3, None),
    "Do not contact": ("#000000", 3, "1 3"),
}

LEGEND = """
{% macro html(this, kwargs) %}
<details id="oslegend" style="position: fixed; bottom: 22px; left: 10px; z-index: 9999; background: rgba(255,255,255,.94);
  padding: 6px 9px; border-radius: 6px; font: 12px/1.45 system-ui, sans-serif; box-shadow: 0 1px 4px rgba(0,0,0,.3);
  max-width: 230px">
  <summary style="cursor:pointer; font-weight:600">Legend</summary>
  <b>Permit classification (fill)</b><br>
  <span style="color:#2e7d32">●</span> Solar, no battery record<br>
  <span style="color:#1565c0">●</span> Solar + battery recorded<br>
  <span style="color:#6a1b9a">●</span> Battery, no solar record<br>
  <span style="color:#757575">●</span> No solar/battery records<br>
  <span style="color:#ef6c00">●</span> Uncertain / ambiguous<br>
  <b>Canvassing (outline)</b><br>
  <span style="color:#00c853">◯</span> Interested · <span style="color:#d50000">◯</span> Appt ·
  <span style="color:#fbc02d">◯</span> No answer · <span style="color:#ff6d00">◌</span> Follow-up ·
  <b>◯</b> Closed · white = not visited
</details>
<script>  // open by default on wide screens, collapsed on phones so it does not cover the map
  if (window.innerWidth > 600) document.getElementById("oslegend").open = true;
</script>
{% endmacro %}
"""


def popup_html(r: dict, coverage: str) -> str:
    e = lambda s: html.escape(str(s if s is not None and not (isinstance(s, float) and math.isnan(s)) else "—"))  # noqa: E731
    age = r.get("Solar age")
    age_txt = "—" if age is None or pd.isna(age) else f"{int(age)} yrs"
    loc_note = "" if r.get("Location") == C.GEO_VERIFIED else f"<br><i>Location: {e(r.get('Location'))}</i>"
    return f"""
    <div style="font:13px/1.45 system-ui,sans-serif;min-width:230px;max-width:290px">
      <b style="font-size:14px">{e(r.get('Matched address') or r.get('Address'))}</b><br>
      <b>{e(r.get('Classification'))}</b><br>
      Solar permit year: {e(r.get('First solar year'))} · age {age_txt}<br>
      Battery: {e(r.get('Battery'))} {('(' + str(int(r['Battery year'])) + ')') if r.get('Battery year') else ''}<br>
      Contractor: {e(r.get('Solar contractor') or '—')}<br>
      Canvass: <b>{e(r.get('Canvass status'))}</b><br>
      Notes: {e((r.get('Notes') or '—')[:140])}<br>
      Match: {e(r.get('Match confidence'))}{loc_note}<br>
      <span style="color:#666">{e(coverage)}</span><br>
      <a href="{r.get('Google Maps')}" target="_blank">Google Maps</a> ·
      <a href="{r.get('Apple Maps')}" target="_blank">Apple Maps</a> ·
      <a href="{r.get('Directions')}" target="_blank">Directions</a><br>
      <i>Click the marker, then use the details panel to edit status/notes or view permits.</i>
    </div>"""


def _build_map(sig: str, _rows: tuple, selected_uid: str | None, only_selected: bool, coverage: str,
               basemap: str, highlight: tuple):
    df = pd.DataFrame(list(_rows), columns=["uid", "lat", "lon", "rec"])
    m = folium.Map(location=OAHU_CENTER, zoom_start=11, tiles=None, control_scale=True, prefer_canvas=True)
    folium.TileLayer("OpenStreetMap", name="Street (OpenStreetMap)", show=basemap == "Street").add_to(m)
    folium.TileLayer(
        tiles="https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}",
        attr="Imagery © Esri, Maxar, Earthstar Geographics", name="Satellite (Esri World Imagery)",
        show=basemap == "Satellite").add_to(m)
    cluster = MarkerCluster(name="Properties", options={"disableClusteringAtZoom": 18, "chunkedLoading": True,
                                                        "spiderfyOnMaxZoom": True, "maxClusterRadius": 45}).add_to(m)
    for uid, lat, lon, rec in df.itertuples(index=False):
        if only_selected and uid not in highlight and uid != selected_uid:
            continue
        fill = C.CLASS_COLORS.get(rec.get("Classification"), "#757575")
        stroke, weight, dash = STATUS_OUTLINE.get(rec.get("Canvass status"), ("#ffffff", 1.5, None))
        big = uid == selected_uid or uid in highlight
        folium.CircleMarker(
            location=(lat, lon), radius=11 if big else 8, color="#ffeb3b" if big else stroke,
            weight=5 if big else weight, dash_array=dash, fill=True, fill_color=fill, fill_opacity=0.9,
            tooltip=html.escape(str(rec.get("Matched address") or rec.get("Address"))),
            popup=folium.Popup(popup_html(rec, coverage), max_width=300),
        ).add_to(cluster)
    if selected_uid is not None:
        sel = df[df["uid"] == selected_uid]
        if not sel.empty:
            folium.Marker((sel.iloc[0]["lat"], sel.iloc[0]["lon"]), icon=folium.Icon(color="red", icon="star"),
                          tooltip="Selected property").add_to(m)
    Fullscreen(position="topleft").add_to(m)
    LocateControl(auto_start=False, position="topleft",
                  strings={"title": "Show my location (asks browser permission)"}).add_to(m)
    Draw(export=False, position="topleft",
         draw_options={"polyline": False, "circle": False, "marker": False, "circlemarker": False,
                       "rectangle": {"shapeOptions": {"color": "#6200ea"}}, "polygon": {"shapeOptions": {"color": "#6200ea"}}},
         edit_options={"edit": False}).add_to(m)
    folium.LayerControl(collapsed=True).add_to(m)
    legend = MacroElement()
    legend._template = Template(LEGEND)
    m.get_root().add_child(legend)
    if len(df):
        m.fit_bounds([[df["lat"].min(), df["lon"].min()], [df["lat"].max(), df["lon"].max()]], padding=(30, 30))
    return m


def point_in_polygon(lat, lon, ring) -> bool:
    inside = False
    n = len(ring)
    for i in range(n):
        x1, y1 = ring[i]
        x2, y2 = ring[(i + 1) % n]
        if (y1 > lat) != (y2 > lat):
            xin = (x2 - x1) * (lat - y1) / ((y2 - y1) or 1e-12) + x1
            if lon < xin:
                inside = not inside
    return inside


def render_map(df: pd.DataFrame, key: str, coverage: str, height: int = 620) -> dict:
    """Render map for the (already filtered) frame. Returns {'clicked_uid', 'drawn_uids'}."""
    mapped = df.dropna(subset=["lat", "lon"])
    unmapped = len(df) - len(mapped)
    c1, c2, c3, c4 = st.columns([1.2, 1.2, 1.3, 1.3])
    basemap = c1.segmented_control("Basemap", ["Street", "Satellite"], default="Street", key=f"{key}_bm",
                                   label_visibility="collapsed") or "Street"
    only_sel = c2.toggle("Selected only", key=f"{key}_onlysel",
                         help="Show only the selected / drawn-selection properties")
    if c3.button("⤢ Fit all visible", key=f"{key}_fit", width="stretch"):
        st.session_state[f"{key}_mapview"] = None
    if c4.button("↺ Reset map view", key=f"{key}_reset", width="stretch"):
        st.session_state[f"{key}_mapview"] = {"center": OAHU_CENTER, "zoom": 10}
        st.session_state.pop("selected_uid", None)
    search = st.text_input("Find an address on the map", key=f"{key}_find", placeholder="e.g. 91-1234 Kaipu")
    if search:
        hit = mapped[mapped["Matched address"].fillna("").str.contains(search.upper(), regex=False)
                     | mapped["Address"].fillna("").str.upper().str.contains(search.upper(), regex=False)]
        if hit.empty:
            st.caption("No mapped property matches that text.")
        else:
            st.session_state["selected_uid"] = hit.iloc[0]["uid"]

    sel = st.session_state.get("selected_uid")
    highlight = tuple(st.session_state.get(f"{key}_drawn", []))
    rec_cols = ["Matched address", "Address", "Classification", "Canvass status", "First solar year", "Solar age",
                "Battery", "Battery year", "Solar contractor", "Notes", "Match confidence", "Location",
                "Google Maps", "Apple Maps", "Directions"]
    rows = tuple(
        (u, float(la), float(lo), {c: (None if v is None or (not isinstance(v, str) and pd.isna(v)) else v)
                                    for c, v in zip(rec_cols, vals)})
        for u, la, lo, *vals in mapped[["uid", "lat", "lon", *rec_cols]].itertuples(index=False, name=None))
    sig = str(hash(repr([(r[0], r[1], r[2], sorted(r[3].items(), key=lambda kv: kv[0])) for r in rows])))
    m = _build_map(sig, rows, sel, only_sel, coverage, basemap, highlight)

    view = st.session_state.get(f"{key}_mapview")
    center = zoom = None
    if sel is not None and st.session_state.get(f"{key}_focus") == sel:
        s = mapped[mapped["uid"] == sel]
        if not s.empty:
            center, zoom = (float(s.iloc[0]["lat"]), float(s.iloc[0]["lon"])), 18
    elif view:
        center, zoom = view.get("center"), view.get("zoom")
    out = st_folium(m, key=f"{key}_map", height=height, use_container_width=True, center=center, zoom=zoom,
                    returned_objects=["last_object_clicked", "last_active_drawing"])
    st.caption(f"{len(mapped):,} mapped · {unmapped:,} without reliable coordinates (listed in the table, "
               f"not placed on the map). Markers use official TMK parcel centroids; approximate locations are noted "
               f"in each popup. Tiles © OpenStreetMap contributors / Esri.")

    result = {"clicked_uid": None, "drawn_uids": None}
    clicked = (out or {}).get("last_object_clicked")
    if clicked and clicked.get("lat") is not None:
        d = (mapped["lat"] - clicked["lat"]) ** 2 + (mapped["lon"] - clicked["lng"]) ** 2
        if len(d) and d.min() < 1e-9:
            uid = mapped.loc[d.idxmin(), "uid"]
            if st.session_state.get(f"{key}_lastclick") != (clicked["lat"], clicked["lng"]):
                st.session_state[f"{key}_lastclick"] = (clicked["lat"], clicked["lng"])
                result["clicked_uid"] = uid
    drawing = (out or {}).get("last_active_drawing")
    if drawing and drawing.get("geometry", {}).get("type") == "Polygon":
        ring = drawing["geometry"]["coordinates"][0]
        sig_d = str(ring[:4])
        if st.session_state.get(f"{key}_lastdraw") != sig_d:
            st.session_state[f"{key}_lastdraw"] = sig_d
            inside = [u for u, la, lo in mapped[["uid", "lat", "lon"]].itertuples(index=False, name=None)
                      if point_in_polygon(la, lo, ring)]
            result["drawn_uids"] = inside
    return result
