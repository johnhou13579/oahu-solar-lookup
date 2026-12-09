"""Map + list in one HTML component for the Sunrun Homes page.

Everything that only changes what you look at (selecting a home, filtering by color, zooming, copying an address)
happens in the browser, so it is instant and never reloads the page. Only "Check next 25" goes back to the server.
Phone: color key, map, then a scrolling list. Desktop: list on the left, map on the right.
"""
from __future__ import annotations

import json

import streamlit.components.v1 as components

from .. import dpp
from . import quick as Q

# One meaning per color, used for the dots, the list and the key.
STATUSES = {  # key: (color, short label for the key, status line)
    "nobat": ("#2e7d32", "No battery — knock", "No battery on record"),     # green
    "bat": ("#d32f2f", "Has battery", "Battery on record"),                  # red
    "todo": ("#a8a8a8", "Not checked", "Battery not checked yet"),          # grey
    "err": ("#424242", "Couldn't read", "Couldn't read the City site — try again"),  # dark grey
    "nosolar": ("#8e24aa", "No solar found", "No solar wording on the City site"),   # purple
}
EMOJI_TO_STATUS = {None: "todo", "☀️": "nobat", "🔋": "bat", "⚪": "nosolar", "⚠️": "err"}

_CITY_BTN = ("flex:1;padding:7px 2px;border:1px solid #ccc;border-radius:8px;background:#fff;color:#222;"
             "font:500 13px system-ui,sans-serif;cursor:pointer;white-space:nowrap")


def city_button(url: str) -> str:
    return dpp.permits_tab_form(url, "🏛 City", _CITY_BTN)


def render(homes: list[dict], bounds, route: bool, sig: str, height: int = 760):  # 760 fits a phone screen below the header
    """homes: dicts with key, addr, lat, lon, status, meta, verdict, dist, go, city (HTML), details (HTML)."""
    data = json.dumps({"homes": homes, "bounds": bounds, "route": route, "sig": sig,
                       "statuses": {k: [c, lab, line] for k, (c, lab, line) in STATUSES.items()}}
                      ).replace("</", "<\\/")
    qcss = Q.CSS.replace("<style>", "").replace("</style>", "")
    components.html(f"""<!doctype html><html><head>
<meta name="viewport" content="width=device-width, initial-scale=1">
<link rel="stylesheet" href="https://cdn.jsdelivr.net/npm/leaflet@1.9.4/dist/leaflet.css">
<script src="https://cdn.jsdelivr.net/npm/leaflet@1.9.4/dist/leaflet.js"></script>
<style>
{qcss}
* {{box-sizing:border-box}}
html,body {{margin:0;height:100%;font:14px system-ui,-apple-system,sans-serif;color:#222}}
#wrap {{display:flex;flex-direction:column;height:100%}}
#key {{display:flex;flex-wrap:wrap;gap:5px;padding:0 0 6px}}
.chip {{display:flex;align-items:center;gap:5px;padding:4px 9px;border:1px solid #ddd;border-radius:14px;
        background:#fff;font-size:12.5px;cursor:pointer;user-select:none}}
.chip.off {{opacity:.38;text-decoration:line-through}}
.chip b {{font-weight:600}}
.dot {{width:12px;height:12px;border-radius:50%;flex:none;border:2px solid #fff;box-shadow:0 0 0 1px #0003}}
#body {{flex:1;display:flex;flex-direction:column;min-height:0;gap:8px}}
#map {{height:300px;flex:none;border-radius:10px;border:1px solid #ddd}}
#list {{flex:1;overflow-y:auto;min-height:0;border:1px solid #e3e3e3;border-radius:10px;
        -webkit-overflow-scrolling:touch}}
@media (min-width:760px) {{
  #body {{flex-direction:row-reverse}}
  #map {{height:auto;flex:1}}
  #list {{flex:0 0 min(400px,42%)}}
}}
.item {{display:flex;gap:9px;padding:9px 10px;border-bottom:1px solid #eee;cursor:pointer}}
.item.sel {{background:#fff8e1;box-shadow:inset 4px 0 0 #ff9800}}
.item .dot {{margin-top:4px;width:14px;height:14px}}
.main {{flex:1;min-width:0}}
.addr {{font-weight:650;font-size:14.5px}}
.n {{color:#999;font-weight:500;font-size:12px;margin-right:4px}}
.dist {{color:#888;font-weight:400;font-size:12px}}
.meta {{color:#555;font-size:12.5px;margin-top:1px}}
.st {{font-size:12.5px;font-weight:600;margin-top:2px}}
.btns {{display:flex;gap:6px;margin-top:7px}}
.btns a,.btns button {{flex:1;padding:7px 2px;border:1px solid #ccc;border-radius:8px;background:#fff;color:#222;
        font:500 13px system-ui,sans-serif;text-align:center;text-decoration:none;cursor:pointer;white-space:nowrap}}
details {{margin-top:6px;font-size:12.5px}}
summary {{color:#555;cursor:pointer}}
.empty {{padding:20px;color:#777;text-align:center}}
.locate {{background:#fff;border:2px solid #0003;border-radius:6px;width:34px;height:34px;font-size:17px;cursor:pointer}}
.leaflet-popup-content {{margin:9px 11px;font-size:13px}}
</style></head><body>
<div id="wrap"><div id="key"></div><div id="body"><div id="map"></div><div id="list"></div></div></div>
<script>
const D = JSON.parse({json.dumps(data)});
const S = D.statuses, H = D.homes;
const store = window.sessionStorage;
const hidden = new Set(JSON.parse(store.getItem("fm_hidden") || "[]"));
const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({{"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}})[c]);

// --- color key, doubling as filter chips -------------------------------------------------------------
function drawKey() {{
  const counts = {{}}; H.forEach(h => counts[h.status] = (counts[h.status] || 0) + 1);
  document.getElementById("key").innerHTML = Object.entries(S).filter(([k]) => counts[k]).map(([k, [c, lab]]) =>
    `<span class="chip ${{hidden.has(k) ? "off" : ""}}" data-k="${{k}}"><span class="dot" style="background:${{c}}"></span>`
    + `${{lab}} <b>${{counts[k]}}</b></span>`).join("")
    + `<span class="chip" style="border:0;color:#888;cursor:default">tap to hide/show</span>`;
  document.querySelectorAll(".chip[data-k]").forEach(el => el.onclick = () => {{
    const k = el.dataset.k; hidden.has(k) ? hidden.delete(k) : hidden.add(k);
    store.setItem("fm_hidden", JSON.stringify([...hidden])); drawKey(); applyFilter();
  }});
}}

// --- map ---------------------------------------------------------------------------------------------
const map = L.map("map", {{zoomControl: true}});
L.tileLayer("https://{{s}}.tile.openstreetmap.org/{{z}}/{{x}}/{{y}}.png",
  {{maxZoom: 19, attribution: "© OpenStreetMap"}}).addTo(map);
const saved = JSON.parse(store.getItem("fm_view") || "null");
if (saved && saved.sig === D.sig) map.setView(saved.c, saved.z);
else if (D.bounds) map.fitBounds(D.bounds, {{padding: [18, 18]}});
else map.setView([21.45, -157.98], 10);
map.on("moveend", () => store.setItem("fm_view", JSON.stringify({{sig: D.sig, c: map.getCenter(), z: map.getZoom()}})));

if (D.route && H.length > 1)
  L.polyline(H.filter(h => h.lat != null).map(h => [h.lat, h.lon]),
             {{color: "#ff9800", weight: 3, opacity: .7, dashArray: "6 6"}}).addTo(map);

const base = h => ({{color: "#fff", weight: 2, dashArray: null}});  // color = status only
const marks = H.map((h, i) => {{
  if (h.lat == null) return null;
  // dots we couldn't put on a building sit at the lot center (said in the label, not the color)
  const m = L.circleMarker([h.lat, h.lon], {{radius: 8, fillOpacity: .95, fillColor: S[h.status][0],
                                             ...base(h)}}).addTo(map);
  m.bindTooltip(h.addr + (h.spot === "lot" ? " (lot center)" : ""), {{direction: "top"}});
  m.on("click", () => select(i, "map"));
  return m;
}});

// my location (needs https on a phone)
const Loc = L.Control.extend({{onAdd() {{
  const b = L.DomUtil.create("button", "locate"); b.title = "Show my location"; b.textContent = "📍";
  L.DomEvent.disableClickPropagation(b);
  b.onclick = () => {{
    if (!navigator.geolocation) return alert("Location isn't available in this browser.");
    navigator.geolocation.getCurrentPosition(p => {{
      const ll = [p.coords.latitude, p.coords.longitude];
      if (window._me) window._me.setLatLng(ll);
      else window._me = L.circleMarker(ll, {{radius: 7, color: "#fff", weight: 3, fillColor: "#1e88e5", fillOpacity: 1}})
        .addTo(map).bindTooltip("You");
      map.setView(ll, Math.max(map.getZoom(), 17));
    }}, () => alert("Couldn't get your location. On a phone this needs the https link."),
       {{enableHighAccuracy: true, timeout: 10000}});
  }};
  return b;
}}}});
new Loc({{position: "topleft"}}).addTo(map);

// --- list --------------------------------------------------------------------------------------------
const list = document.getElementById("list");
list.innerHTML = H.length ? H.map((h, i) => `
  <div class="item" id="it${{i}}" data-i="${{i}}">
    <span class="dot" style="background:${{S[h.status][0]}}"></span>
    <div class="main">
      <div class="addr"><span class="n">${{i + 1}}</span>${{esc(h.addr)}} <span class="dist">${{h.dist || ""}}</span></div>
      <div class="meta">${{esc(h.meta)}}</div>
      ${{h.owner ? `<div class="meta">👤 ${{esc(h.owner)}}</div>` : ""}}
      ${{h.owner_note ? `<div class="meta" style="color:#888;font-size:11.5px">${{esc(h.owner_note)}}</div>` : ""}}
      <div class="st" style="color:${{h.status === "todo" ? "#777" : S[h.status][0]}}">${{esc(h.verdict || S[h.status][2])}}</div>
      <div class="btns">
        <button data-copy="${{esc(h.addr)}}">📋 Copy</button>
        ${{h.city}}
        <a href="${{esc(h.go)}}" target="_blank">🧭 Go</a>
      </div>
      ${{h.details ? `<details><summary>Permit details</summary>${{h.details}}</details>` : ""}}
    </div>
  </div>`).join("") : `<div class="empty">No homes to show.</div>`;

list.addEventListener("click", e => {{
  const cp = e.target.closest("button[data-copy]");
  if (cp) return copy(cp);
  if (e.target.closest("a,button,form,details")) return;   // the buttons do their own thing
  const it = e.target.closest(".item"); if (it) select(+it.dataset.i, "list");
}});
list.addEventListener("scroll", () => store.setItem("fm_scroll", JSON.stringify({{sig: D.sig, y: list.scrollTop}})));
const sc = JSON.parse(store.getItem("fm_scroll") || "null");
if (sc && sc.sig === D.sig) list.scrollTop = sc.y;

let cur = -1;
function select(i, from) {{
  if (cur >= 0) {{
    document.getElementById("it" + cur)?.classList.remove("sel");
    marks[cur]?.setStyle({{radius: 8, ...base(H[cur])}});
  }}
  cur = i; store.setItem("fm_sel", JSON.stringify({{sig: D.sig, i}}));
  const it = document.getElementById("it" + i); it?.classList.add("sel");
  const m = marks[i];
  if (m) {{
    m.setStyle({{radius: 13, color: "#111", weight: 4, dashArray: null}}); m.bringToFront();
    if (from === "list") map.panTo(m.getLatLng(), {{animate: true}});
    m.openTooltip();
  }}
  if (from === "map" && it) list.scrollTo({{top: it.offsetTop - list.offsetTop - 6, behavior: "smooth"}});
}}
const ss = JSON.parse(store.getItem("fm_sel") || "null");
if (ss && ss.sig === D.sig && ss.i < H.length) select(ss.i, "restore");

function applyFilter() {{
  H.forEach((h, i) => {{
    const off = hidden.has(h.status);
    document.getElementById("it" + i).style.display = off ? "none" : "";
    if (marks[i]) off ? map.removeLayer(marks[i]) : marks[i].addTo(map);
  }});
}}

async function copy(b) {{
  const t = b.dataset.copy; let ok = false;
  try {{ await navigator.clipboard.writeText(t); ok = true; }} catch (e) {{}}
  if (!ok) {{ const a = document.createElement("textarea"); a.value = t; a.style.position = "fixed"; a.style.opacity = "0";
    document.body.appendChild(a); a.focus(); a.select(); a.setSelectionRange(0, 999);
    try {{ ok = document.execCommand("copy"); }} catch (e) {{}} a.remove(); }}
  b.textContent = ok ? "✓ Copied" : "Long-press"; setTimeout(() => b.textContent = "📋 Copy", 1800);
}}

drawKey(); applyFilter();
</script></body></html>""", height=height)
