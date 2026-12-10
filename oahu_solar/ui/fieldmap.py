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
    "done": ("#00897b", "Knocked", "Knocked ✓"),                            # teal
    "nothome": ("#ef6c00", "Not home — come back", "Not home — come back"),  # orange
    "noint": ("#795548", "Not interested", "Not interested"),                # brown
}
VISITS = ("done", "nothome", "noint")  # what a door-knock can end in (kept with the time, for the day-by-day history)
EMOJI_TO_STATUS = {None: "todo", "☀️": "nobat", "🔋": "bat", "⚪": "nosolar", "⚠️": "err"}

_CITY_BTN = ("flex:1;padding:7px 2px;border:1px solid #ccc;border-radius:8px;background:#fff;color:#222;"
             "font:500 13px system-ui,sans-serif;cursor:pointer;white-space:nowrap")


def city_button(url: str) -> str:
    return dpp.permits_tab_form(url, "🏛 City", _CITY_BTN)


def render(homes: list[dict], bounds, route: bool, sig: str, height: int = 760,  # 760 fits a phone screen
           sync: dict | None = None, place: str = "HI", knock: bool = True, me: tuple | None = None):
    """homes: dicts with key, addr, lat, lon, status, meta, verdict, dist, go, city (HTML), details (HTML).

    knock: no-battery homes get ✓ Knocked / 🚪 Not home / ✋ Not interested. Each tap is kept with its time in Supabase
    (sync) so phone and laptop share them, else in this browser's own storage; either way they survive restarts.
    me: (lat, lon) of the phone, drawn as a blue "You" dot."""
    data = json.dumps({"homes": homes, "bounds": bounds, "route": route, "sig": sig, "sync": sync,
                       "place": place, "knock": knock, "visits": VISITS, "me": me,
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
#key {{display:flex;flex-wrap:wrap;gap:5px;padding:0 0 6px;align-items:center}}
.btns2 {{display:flex;gap:6px;margin-top:6px}}
.btns2 button {{flex:1;padding:6px 2px;border:1px solid #ddd;border-radius:8px;background:#fafafa;color:#333;
        font:500 12.5px system-ui,sans-serif;cursor:pointer}}
.item.visited {{opacity:.6}}
.btns2 button.on {{background:#263238;color:#fff;border-color:#263238}}
.last {{font-size:11.5px;color:#666;margin-top:2px}}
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
.find input {{width:150px;height:34px;border:2px solid #0003;border-radius:6px;padding:0 8px;font-size:16px;
  background:#fff;box-sizing:border-box}}
.pinw {{background:none;border:0;font-size:26px;line-height:28px}}
.locate {{background:#fff;border:2px solid #0003;border-radius:6px;width:34px;height:34px;font-size:17px;cursor:pointer}}
.leaflet-popup-content {{margin:9px 11px;font-size:13px}}
.lblw {{background:none;border:0}}
.lbl {{display:inline-block;background:#fff;border:2px solid;border-radius:5px;padding:0 4px;font:700 12px/14px system-ui,
  sans-serif;color:#111;white-space:nowrap;box-shadow:0 1px 3px rgba(0,0,0,.35);cursor:pointer}}
</style></head><body>
<div id="wrap"><div id="key"></div><div id="body"><div id="map"></div><div id="list"></div></div></div>
<script>
const D = JSON.parse({json.dumps(data)});
const S = D.statuses;

// --- Saved list -------------------------------------------------------------------------------------------
// No-battery homes are added automatically. With Supabase set up (D.sync) the list lives there, shared by phone and
// laptop; without it, in this browser's own storage. Either way it survives restarts of the hosted app.
const LS = (() => {{ try {{ return window.parent.localStorage; }} catch (e) {{ return window.localStorage; }} }})();
const SK = "osl_saved";
const localLoad = () => {{ try {{ return JSON.parse(LS.getItem(SK) || "{{}}"); }} catch (e) {{ return {{}}; }} }};
const localKeep = o => {{ try {{ LS.setItem(SK, JSON.stringify(o)); }} catch (e) {{}} }};
const SY = D.sync;
const VIS = new Set(D.visits);
const api = (q, opt = {{}}) => fetch(SY.url + "/rest/v1/saved_homes" + q, {{...opt, headers: {{apikey: SY.key,
  Authorization: "Bearer " + SY.key, "Content-Type": "application/json", ...(opt.headers || {{}})}}}})
  .then(r => {{ if (!r.ok) throw new Error("sync " + r.status); return r; }});
const slim = h => ({{...h, dist: "", details: ""}});
const Saved = {{
  async marks() {{  // {{key: {{status, visits}}}} for the homes with a door-knock outcome
    const loc = localLoad(), mine = Object.entries(loc).filter(([k, v]) => VIS.has(v.status));
    if (!SY) return Object.fromEntries(mine.map(([k, v]) => [k, {{status: v.status, visits: v.visits || []}}]));
    if (mine.length)  // this device's marks from before sync: move them up
      await api("?on_conflict=key", {{method: "POST", headers: {{Prefer: "resolution=merge-duplicates,return=minimal"}},
        body: JSON.stringify(mine.map(([k, v]) => ({{key: k, data: slim(v), status: v.status}})))}});
    if (Object.keys(loc).length) localKeep({{}});
    const rows = await (await api("?select=key,status,visits:data->visits&status=in.(" + [...VIS].join(",") + ")")).json();
    return Object.fromEntries(rows.map(x => [x.key, {{status: x.status, visits: x.visits || []}}]));
  }},
  async visit(h, outcome) {{  // record a door-knock (outcome) or take back the last one (null); returns the new status
    const visits = [...(h.visits || [])];
    if (outcome) visits.push({{at: new Date().toISOString(), o: outcome}}); else visits.pop();
    const status = outcome || (visits.length ? visits[visits.length - 1].o : "nobat");
    const row = {{...slim(h), status, visits}};
    if (!SY) {{ const sv = localLoad(); sv[h.key] = row; localKeep(sv); }}
    else await api("?on_conflict=key", {{method: "POST", headers: {{Prefer: "resolution=merge-duplicates,return=minimal"}},
      body: JSON.stringify([{{key: h.key, data: row, status}}])}});
    h.visits = visits;
    return status;
  }},
}};

async function boot() {{
  let H = D.homes, note = "";
  if (D.knock) {{
    try {{
      const m = await Saved.marks();
      H.forEach(h => {{ const v = m[h.key]; if (v && h.status === "nobat") {{ h.status = v.status; h.visits = v.visits; }} }});
    }} catch (e) {{ note = "⚠ couldn't load your door-knock marks"; }}
  }}
  main(H, note);
}}
const store = window.sessionStorage;
const hidden = new Set(JSON.parse(store.getItem("fm_hidden") || "[]"));
const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({{"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}})[c]);

function main(H, note) {{
// --- color key, doubling as filter chips -------------------------------------------------------------
function drawKey() {{
  const counts = {{}}; H.forEach(h => counts[h.status] = (counts[h.status] || 0) + 1);
  document.getElementById("key").innerHTML = Object.entries(S).filter(([k]) => counts[k]).map(([k, [c, lab]]) =>
    `<span class="chip ${{hidden.has(k) ? "off" : ""}}" data-k="${{k}}"><span class="dot" style="background:${{c}}"></span>`
    + `${{lab}} <b>${{counts[k]}}</b></span>`).join("")
    + `<span class="chip" style="border:0;color:#888;cursor:default">tap to hide/show</span>`
    + (H.length ? `<span class="chip" id="csv">⬇ CSV</span>` : "")
    + (note ? `<span class="chip" style="border:0;color:#888;cursor:default">${{note}}</span>` : "");
  const csv = document.getElementById("csv");
  if (csv) csv.onclick = () => {{
    const q = v => '"' + String(v ?? "").replace(/"/g, '""') + '"';
    const rows = [["address", "status", "owner", "details", "lat", "lon"]].concat(
      H.map(h => [h.addr, S[h.status][1], h.owner, h.meta, h.lat, h.lon]));
    const a = document.createElement("a");
    a.href = URL.createObjectURL(new Blob([rows.map(r => r.map(q).join(",")).join("\\n")], {{type: "text/csv"}}));
    a.download = "homes.csv"; document.body.appendChild(a); a.click(); a.remove();
  }};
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
  m.bindTooltip(h.addr + (h.spot === "lot" ? " (lot center)" : h.spot === "street" ? " (approximate)" : ""),
                {{direction: "top"}});
  m.on("click", () => select(i, "map"));
  return m;
}});

// house-number labels on the homes worth knocking, where they fit without covering each other
const LABEL = new Set(["nobat", ...VIS]), LABEL_ZOOM = 16;
const labels = H.map((h, i) => {{
  if (h.lat == null || !LABEL.has(h.status)) return null;
  const t = (h.addr.match(/^[0-9]+(?:-[0-9]+)?[A-Z]?(?= )/) || [h.addr])[0];
  const w = t.length * 7 + 12;
  const m = L.marker([h.lat, h.lon], {{keyboard: false, zIndexOffset: 1000, icon: L.divIcon({{className: "lblw",
    html: `<span class="lbl" style="border-color:${{S[h.status][0]}}">${{esc(t)}}</span>`,
    iconSize: [w, 18], iconAnchor: [w / 2, 30]}})}});
  m.on("click", () => select(i, "map"));
  m._w = w;
  return m;
}});
function placeLabels() {{
  const z = map.getZoom(), size = map.getSize(), taken = [];
  const order = labels.map((m, i) => i).filter(i => labels[i]);
  let sel = -1; try {{ sel = cur; }} catch (e) {{}}  // the selected home's label wins a tight spot
  if (sel >= 0) order.sort((a, b) => (b === sel) - (a === sel));
  for (const i of order) {{
    const m = labels[i];
    let ok = z >= LABEL_ZOOM && !hidden.has(H[i].status);
    if (ok) {{
      const p = map.latLngToContainerPoint(m.getLatLng());
      const b = [p.x - m._w / 2 - 2, p.y - 32, p.x + m._w / 2 + 2, p.y - 10];
      ok = b[0] >= 0 && b[2] <= size.x && b[1] >= 0 && b[3] <= size.y &&
           !taken.some(t => b[0] < t[2] && b[2] > t[0] && b[1] < t[3] && b[3] > t[1]);
      if (ok) taken.push(b);
    }}
    ok ? (map.hasLayer(m) || m.addTo(map)) : map.removeLayer(m);
  }}
}}
map.on("zoomend moveend resize", placeLabels);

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
if (D.me) window._me = L.circleMarker(D.me, {{radius: 7, color: "#fff", weight: 3, fillColor: "#1e88e5", fillOpacity: 1}})
  .addTo(map).bindTooltip("You");

// find an address: a home on the list jumps to its dot; any other address gets a pin, with the nearest dot named
const norm = s => String(s || "").toUpperCase().replace(/[^A-Z0-9]/g, "");
const ft = (a, b) => map.distance(a, b) * 3.281;
const Find = L.Control.extend({{onAdd() {{
  const f = L.DomUtil.create("form", "find");
  f.innerHTML = `<input type="search" placeholder="Find address" enterkeyhint="search" aria-label="Find an address on the map">`;
  L.DomEvent.disableClickPropagation(f); L.DomEvent.disableScrollPropagation(f);
  const inp = f.querySelector("input");
  f.onsubmit = async e => {{
    e.preventDefault(); inp.blur();
    const q = inp.value.trim(); if (!q) return;
    const n = norm(q);
    const i = H.findIndex(h => h.lat != null && norm(h.addr).startsWith(n));
    if (i >= 0) {{ hidden.delete(H[i].status); store.setItem("fm_hidden", JSON.stringify([...hidden])); drawKey(); applyFilter();
             select(i, "find"); map.setView([H[i].lat, H[i].lon], 18); return; }}
    inp.disabled = true;
    try {{
      const c = map.getCenter();
      const u = "https://geocode.arcgis.com/arcgis/rest/services/World/GeocodeServer/findAddressCandidates?f=json&maxLocations=1&sourceCountry=USA"
        + "&location=" + c.lng + "," + c.lat + "&SingleLine=" + encodeURIComponent(/,/.test(q) ? q : q + ", " + D.place);
      const r = await (await fetch(u)).json();
      const hit = (r.candidates || [])[0];
      if (!hit || hit.score < 80) {{ alert("Couldn't find that address."); return; }}
      const ll = L.latLng(hit.location.y, hit.location.x);
      let best = null;
      H.forEach((h, j) => {{ if (h.lat != null && !hidden.has(h.status)) {{
        const d = ft(ll, [h.lat, h.lon]); if (!best || d < best.d) best = {{d, j}}; }} }});
      const near = best ? `<br><small>${{Math.round(best.d) < 1000 ? Math.round(best.d) + " ft" : (best.d / 5280).toFixed(1) + " mi"}}`
        + ` from ${{esc(H[best.j].addr)}} (${{esc(S[H[best.j].status][1])}})</small>` : "";
      window._pin?.remove();
      window._pin = L.marker(ll, {{icon: L.divIcon({{className: "pinw", html: "📍", iconSize: [28, 28], iconAnchor: [14, 26]}}),
                                  zIndexOffset: 2000}})
        .addTo(map).bindTooltip(esc(hit.address.split(",")[0]) + near, {{permanent: true, direction: "top", offset: [0, -24]}});
      window._pin.on("click", () => {{ window._pin.remove(); window._pin = null; }});
      map.setView(ll, Math.max(map.getZoom(), 17));
    }} catch (err) {{ alert("Address search isn't available right now."); }}
    finally {{ inp.disabled = false; }}
  }};
  return f;
}}}});
new Find({{position: "topright"}}).addTo(map);

// --- list --------------------------------------------------------------------------------------------
const list = document.getElementById("list");
const when = iso => new Date(iso).toLocaleString([], {{month: "short", day: "numeric", hour: "numeric", minute: "2-digit"}});
const OUT = {{done: "✓ Knocked", nothome: "🚪 Not home", noint: "✋ Not interested"}};
const itemHTML = (h, i) => `
  <div class="item ${{VIS.has(h.status) ? "visited" : ""}}${{i === cur ? " sel" : ""}}" id="it${{i}}" data-i="${{i}}">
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
      ${{D.knock && (h.status === "nobat" || VIS.has(h.status)) ? `<div class="btns2">`
        + Object.entries(OUT).map(([o, lab]) => `<button data-visit="${{o}}" class="${{h.status === o ? "on" : ""}}"`
          + ` title="${{h.status === o ? "Tap again to take it back" : ""}}">${{lab}}</button>`).join("") + `</div>` : ""}}
      ${{h.visits && h.visits.length ? `<div class="last">Last: ${{OUT[h.visits[h.visits.length - 1].o]}} · `
        + `${{when(h.visits[h.visits.length - 1].at)}}${{h.visits.length > 1 ? ` · ${{h.visits.length}} visits` : ""}}</div>` : ""}}
      ${{h.details ? `<details><summary>Permit details</summary>${{h.details}}</details>` : ""}}
    </div>
  </div>`;
let cur = -1;
list.innerHTML = H.length ? H.map(itemHTML).join("") : `<div class="empty">No homes to show.</div>`;

list.addEventListener("click", e => {{
  const cp = e.target.closest("button[data-copy]");
  if (cp) return copy(cp);
  const vb = e.target.closest("button[data-visit]");
  if (vb) {{
    const i = +vb.closest(".item").dataset.i, h = H[i], was = h.status, o = vb.dataset.visit;
    vb.disabled = true;
    Saved.visit(h, was === o ? null : o).then(now => {{
      h.status = now;
      document.getElementById("it" + i).outerHTML = itemHTML(h, i);
      marks[i]?.setStyle({{...base(h), fillColor: S[now][0], radius: i === cur ? 11 : 8}});
      const lm = labels[i];
      if (lm) {{ const op = lm.options.icon.options;
        lm.setIcon(L.divIcon({{...op, html: op.html.replace(S[was][0], S[now][0])}})); }}
      drawKey(); applyFilter(); placeLabels();
    }}, () => {{ vb.disabled = false; alert("Couldn't save that. Check your connection and try again."); }});
    return;
  }}
  if (e.target.closest("a,button,form,details")) return;   // the buttons do their own thing
  const it = e.target.closest(".item"); if (it) select(+it.dataset.i, "list");
}});
list.addEventListener("scroll", () => store.setItem("fm_scroll", JSON.stringify({{sig: D.sig, y: list.scrollTop}})));
const sc = JSON.parse(store.getItem("fm_scroll") || "null");
if (sc && sc.sig === D.sig) list.scrollTop = sc.y;

function select(i, from) {{
  if (cur >= 0) {{
    document.getElementById("it" + cur)?.classList.remove("sel");
    marks[cur]?.setStyle({{radius: 8, ...base(H[cur])}});
  }}
  cur = i; store.setItem("fm_sel", JSON.stringify({{sig: D.sig, i}}));
  placeLabels();
  const it = document.getElementById("it" + i); it?.classList.add("sel");
  const m = marks[i];
  if (m) {{
    m.setStyle({{radius: 13, color: "#111", weight: 4, dashArray: null}}); m.bringToFront();
    if (from === "list") map.panTo(m.getLatLng(), {{animate: true}});
    m.openTooltip();
  }}
  if ((from === "map" || from === "find") && it) list.scrollTo({{top: it.offsetTop - list.offsetTop - 6, behavior: "smooth"}});
}}
const ss = JSON.parse(store.getItem("fm_sel") || "null");
if (ss && ss.sig === D.sig && ss.i < H.length) select(ss.i, "restore");

function applyFilter() {{
  H.forEach((h, i) => {{
    const off = hidden.has(h.status);
    document.getElementById("it" + i).style.display = off ? "none" : "";
    if (marks[i]) off ? map.removeLayer(marks[i]) : marks[i].addTo(map);
  }});
  placeLabels();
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
}}
boot();
</script></body></html>""", height=height)
