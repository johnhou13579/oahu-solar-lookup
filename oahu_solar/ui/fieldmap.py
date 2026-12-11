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
           sync: dict | None = None, place: str = "HI", knock: bool = True, me: tuple | None = None,
           follow: bool = False, phone: bool = False, phones: dict | None = None):
    """homes: dicts with key, addr, lat, lon, status, meta, verdict, dist, go, city (HTML), details (HTML).

    knock: no-battery homes get ✓ Knocked / 🚪 Not home / ✋ Not interested. Each tap is kept with its time in Supabase
    (sync) so phone and laptop share them, else in this browser's own storage; either way they survive restarts.
    me: (lat, lon) of the phone, drawn as a blue "You" dot.
    follow: the whole island on one map that opens where you are; the list shows the homes in view, nearest to the
    middle first. Homes may then be compact [key, addr, lat, lon, status, meta, np, battery permits] (the rest is
    filled in here); battery permits (optional): [[permit, date, status, work], …] from the City's new permit site.
    np (optional): what to search the City's new permit site for (the lot's TMK), for the 🆕 Permits button.
    phone: 🚪 Not home homes get 📞 Find phone (sent to the page's phone bridge, see brand.py); phones: {key: result}.
    Every home can carry 💬 notes, kept like the door-knock marks."""
    data = json.dumps({"homes": homes, "bounds": bounds, "route": route, "sig": sig, "sync": sync,
                       "place": place, "knock": knock, "visits": VISITS, "me": me,
                       "follow": follow, "phone": phone, "phones": phones or {},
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
.follow #map {{height:480px}}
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
.notes {{margin-top:5px;font-size:12.5px;color:#333}}
.notes div {{background:#fffde7;border-left:3px solid #fbc02d;padding:3px 6px;margin-top:3px;border-radius:3px}}
.notes small {{color:#888}}
.noteform {{display:flex;gap:6px;margin-top:6px}}
.noteform textarea {{flex:1;min-height:38px;font:14px system-ui,sans-serif;padding:5px;border:1px solid #ccc;border-radius:6px}}
.noteform button {{padding:0 12px;border:0;border-radius:6px;background:#263238;color:#fff;font:600 13px system-ui}}
.phones {{margin-top:6px;font-size:13px;background:#e8f5e9;border-radius:6px;padding:5px 7px}}
.phones a {{display:inline-block;margin:3px 8px 0 0;padding:4px 8px;background:#2e7d32;color:#fff;border-radius:6px;
  text-decoration:none;font-weight:600}}
.phones small {{color:#555}}
#lhead {{padding:6px 10px;font-size:12px;color:#666;border-bottom:1px solid #eee;background:#fafafa}}
.lbl {{display:inline-block;background:#fff;border:2px solid;border-radius:5px;padding:0 4px;font:700 12px/14px system-ui,
  sans-serif;color:#111;white-space:nowrap;box-shadow:0 1px 3px rgba(0,0,0,.35);cursor:pointer}}
</style></head><body class="{'follow' if follow else ''}">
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
const KEPT = "kept";  // row status of a home with only notes (or a phone lookup), no door-knock outcome
const keep = v => VIS.has(v.status) || (v.notes && v.notes.length);
const Saved = {{
  async marks() {{  // {{key: {{status, visits, notes}}}} for the homes with a door-knock outcome or a note
    const loc = localLoad(), mine = Object.entries(loc).filter(([k, v]) => keep(v));
    if (!SY) return Object.fromEntries(mine.map(([k, v]) => [k, {{status: v.status, visits: v.visits || [], notes: v.notes || []}}]));
    if (mine.length)  // this device's marks from before sync: move them up
      await api("?on_conflict=key", {{method: "POST", headers: {{Prefer: "resolution=merge-duplicates,return=minimal"}},
        body: JSON.stringify(mine.map(([k, v]) => ({{key: k, data: slim(v), status: v.status}})))}});
    if (Object.keys(loc).length) localKeep({{}});
    const rows = await (await api("?select=key,status,visits:data->visits,notes:data->notes&status=in.("
                                  + [...VIS, KEPT].join(",") + ")")).json();
    return Object.fromEntries(rows.map(x => [x.key, {{status: x.status, visits: x.visits || [], notes: x.notes || []}}]));
  }},
  async visit(h, outcome) {{  // record a door-knock (outcome) or take back the last one (null); returns the new status
    const visits = [...(h.visits || [])];
    if (outcome) visits.push({{at: new Date().toISOString(), o: outcome}}); else visits.pop();
    const status = outcome || (visits.length ? visits[visits.length - 1].o : "nobat");
    await this.put(h, {{status, visits}});
    h.visits = visits;
    return status;
  }},
  async note(h, text) {{  // add a note (text) or delete one (a number: its place in the list)
    const notes = [...(h.notes || [])];
    if (typeof text === "number") notes.splice(text, 1); else notes.push({{at: new Date().toISOString(), text}});
    await this.put(h, {{status: h.status, visits: h.visits || [], notes}});
    h.notes = notes;
  }},
  async put(h, ch) {{  // save one home's row; the row's status says whether it has a knock outcome or only notes
    const row = {{...slim(h), visits: h.visits || [], notes: h.notes || [], ...ch}};
    const rs = VIS.has(row.status) ? row.status : (row.notes.length || row.phones) ? KEPT : "nobat";
    if (!SY) {{ const sv = localLoad(); sv[h.key] = {{...row, status: rs}}; localKeep(sv); }}
    else await api("?on_conflict=key", {{method: "POST", headers: {{Prefer: "resolution=merge-duplicates,return=minimal"}},
      body: JSON.stringify([{{key: h.key, data: row, status: rs}}])}});
  }},
}};

function batPermits(ps) {{  // [[permit, date, status, work], …] from the City's new permit site, oldest first
  if (!ps || !ps.length) return {{}};
  const p = ps[ps.length - 1];
  return {{verdict: `Battery permit ${{p[0]}} (${{p[1]}}) · ${{p[2]}}`,
          details: ps.slice().reverse().map(q => `<div>🔋 <b>${{esc(q[0])}}</b> · ${{esc(q[1])}} · ${{esc(q[2])}}`
            + (q[3] ? ` — ${{esc(q[3])}}` : "") + `</div>`).join("")}};
}}

async function boot() {{
  const C = ["nobat", "bat", "todo", "err", "nosolar"];
  let H = D.homes.map(x => Array.isArray(x) ? {{key: x[0], addr: x[1], lat: x[2], lon: x[3], status: C[x[4]], meta: x[5],
    dist: "", details: "", go: "https://www.google.com/maps/dir/?api=1&destination=" + encodeURIComponent(x[1] + ", " + D.place),
    city: `<a href="/?a=${{encodeURIComponent(x[1])}}" target="_blank">🏛 Look up</a>`, np: x[6], ...batPermits(x[7])}} : x),
    note = "";
  H.forEach(h => {{ if (D.phones[h.key]) h.phones = D.phones[h.key]; }});
  if (D.knock) {{
    try {{
      const m = await Saved.marks();
      H.forEach(h => {{ const v = m[h.key]; if (!v) return;
        if (h.status === "nobat" && VIS.has(v.status)) {{ h.status = v.status; h.visits = v.visits; }}
        h.notes = v.notes; }});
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
let placed = true;
if (saved && saved.sig === D.sig && !(D.follow && Date.now() - (saved.t || 0) > 20 * 60000)) map.setView(saved.c, saved.z);
else if (D.follow) {{ map.setView([21.45, -157.98], 11); placed = false; }}  // moved to where you are once that's known
else if (D.bounds) map.fitBounds(D.bounds, {{padding: [18, 18]}});
else map.setView([21.45, -157.98], 10);
map.on("moveend", () => store.setItem("fm_view", JSON.stringify({{sig: D.sig, c: map.getCenter(), z: map.getZoom(), t: Date.now()}})));

if (D.route && H.length > 1)
  L.polyline(H.filter(h => h.lat != null).map(h => [h.lat, h.lon]),
             {{color: "#ff9800", weight: 3, opacity: .7, dashArray: "6 6"}}).addTo(map);

const base = h => ({{color: "#fff", weight: 2, dashArray: null}});  // color = status only
const R = D.follow ? 6 : 8;  // dot size; the whole-island map has thousands, drawn on one canvas so it stays quick
const canvas = D.follow ? L.canvas({{padding: .3, tolerance: 6}}) : undefined;
const marks = H.map((h, i) => {{
  if (h.lat == null) return null;
  // dots we couldn't put on a building sit at the lot center (said in the label, not the color)
  const m = L.circleMarker([h.lat, h.lon], {{radius: R, fillOpacity: .95, fillColor: S[h.status][0], renderer: canvas,
                                             ...base(h)}}).addTo(map);
  m.bindTooltip(h.addr + (h.spot === "lot" ? " (lot center)" : h.spot === "street" ? " (approximate)" : ""),
                {{direction: "top"}});
  m.on("click", () => select(i, "map"));
  return m;
}});

// house-number labels on the homes worth knocking, where they fit without covering each other
const LABEL = new Set(["nobat", ...VIS]), LABEL_ZOOM = 16;
const labels = [];
function label(i) {{
  const h = H[i];
  if (labels[i] !== undefined) return labels[i];
  if (h.lat == null || !LABEL.has(h.status)) return labels[i] = null;
  const t = (h.addr.match(/^[0-9]+(?:-[0-9]+)?[A-Z]?(?= )/) || [h.addr])[0];
  const w = t.length * 7 + 12;
  const m = L.marker([h.lat, h.lon], {{keyboard: false, zIndexOffset: 1000, icon: L.divIcon({{className: "lblw",
    html: `<span class="lbl" style="border-color:${{S[h.status][0]}}">${{esc(t)}}</span>`,
    iconSize: [w, 18], iconAnchor: [w / 2, 30]}})}});
  m.on("click", () => select(i, "map"));
  m._w = w;
  return labels[i] = m;
}}
function placeLabels() {{
  const z = map.getZoom(), size = map.getSize(), taken = [], vb = map.getBounds().pad(.1);
  const keep = new Set();
  const order = z < LABEL_ZOOM ? [] :
    H.map((h, i) => i).filter(i => H[i].lat != null && vb.contains([H[i].lat, H[i].lon]) && label(i));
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
    if (ok) {{ keep.add(i); map.hasLayer(m) || m.addTo(map); }}
  }}
  labels.forEach((m, i) => {{ if (m && !keep.has(i) && map.hasLayer(m)) map.removeLayer(m); }});
}}
map.on("zoomend moveend resize", placeLabels);

// my location (needs https on a phone)
map.createPane("me").style.zIndex = 650;  // the blue You dot, above the house-number labels
const Loc = L.Control.extend({{onAdd() {{
  const b = L.DomUtil.create("button", "locate"); b.title = "Show my location"; b.textContent = "📍";
  L.DomEvent.disableClickPropagation(b);
  b.onclick = () => {{
    if (!navigator.geolocation) return alert("Location isn't available in this browser.");
    navigator.geolocation.getCurrentPosition(p => {{
      const ll = [p.coords.latitude, p.coords.longitude];
      if (window._me) window._me.setLatLng(ll);
      else window._me = L.circleMarker(ll, {{radius: 7, color: "#fff", weight: 3, fillColor: "#1e88e5", fillOpacity: 1, pane: "me"}})
        .addTo(map).bindTooltip("You");
      map.setView(ll, Math.max(map.getZoom(), 17));
    }}, () => alert("Couldn't get your location. On a phone this needs the https link."),
       {{enableHighAccuracy: true, timeout: 10000}});
  }};
  return b;
}}}});
new Loc({{position: "topleft"}}).addTo(map);
if (D.follow && navigator.geolocation)
  navigator.geolocation.watchPosition(p => {{
    const ll = [p.coords.latitude, p.coords.longitude];
    if (window._me) window._me.setLatLng(ll);
    else window._me = L.circleMarker(ll, {{radius: 7, color: "#fff", weight: 3, fillColor: "#1e88e5", fillOpacity: 1, pane: "me",
                                          interactive: false}}).addTo(map);
    if (!placed) {{ placed = true; map.setView(ll, 17); }}
  }}, () => {{}}, {{enableHighAccuracy: true, maximumAge: 15000}});
if (D.me) window._me = L.circleMarker(D.me, {{radius: 7, color: "#fff", weight: 3, fillColor: "#1e88e5", fillOpacity: 1, pane: "me"}})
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
// Normally every home, in order. On the whole-island map (D.follow): the homes on screen, nearest to the middle first,
// redrawn as you move the map, with the selected home kept on top.
const list = document.getElementById("list");
const when = iso => new Date(iso).toLocaleString([], {{month: "short", day: "numeric", hour: "numeric", minute: "2-digit"}});
const OUT = {{done: "✓ Knocked", nothome: "🚪 Not home", noint: "✋ Not interested"}};
const FOLLOW_MAX = 40;
const tel = n => `(${{n.slice(0, 3)}}) ${{n.slice(3, 6)}}-${{n.slice(6)}}`;
const phonesHTML = p => p.nomatch ? `<div class="phones">📞 BatchData found no one at this address.</div>` :
  `<div class="phones">📞 <b>${{esc(p.name || p.owner)}}</b>`
  + (p.owner && p.name && p.owner.split(" ").pop() !== p.name.split(" ").pop() ? ` <small>(owner on record: ${{esc(p.owner)}})</small>` : "")
  + (p.flags.includes("litigator") ? `<br><b style="color:#c62828">⚠ Known phone-law litigator: don't call or text.</b>` : "")
  + (p.flags.includes("deceased") ? ` <small>(listed as deceased)</small>` : "")
  + `<br>` + (p.ok.length ? p.ok.map(x => `<a href="tel:+1${{esc(x.n)}}">${{tel(x.n)}} <small style="color:#dfd">${{x.type}}</small></a>`).join("")
             : "No number that's safe to call.")
  + (p.left_out ? `<br><small>${{p.left_out}} more left out: disconnected or on the Do Not Call list.</small>` : "")
  + `<br><small>Looked up ${{when(p.at)}}</small></div>`;
const notesHTML = h => (h.notes || []).length ? `<div class="notes">` + h.notes.map((n, j) =>
  `<div>💬 ${{esc(n.text)}} <small>· ${{when(n.at)}} · <a href="#" data-delnote="${{j}}" style="color:#888">delete</a></small></div>`).join("")
  + `</div>` : "";
const itemHTML = (h, i, n) => `
  <div class="item ${{VIS.has(h.status) ? "visited" : ""}}${{i === cur ? " sel" : ""}}" id="it${{i}}" data-i="${{i}}" data-n="${{n}}">
    <span class="dot" style="background:${{S[h.status][0]}}"></span>
    <div class="main">
      <div class="addr"><span class="n">${{n}}</span>${{esc(h.addr)}} <span class="dist">${{h.dist || ""}}</span></div>
      <div class="meta">${{esc(h.meta)}}</div>
      ${{h.owner ? `<div class="meta">👤 ${{esc(h.owner)}}</div>` : ""}}
      ${{h.owner_note ? `<div class="meta" style="color:#888;font-size:11.5px">${{esc(h.owner_note)}}</div>` : ""}}
      <div class="st" style="color:${{h.status === "todo" ? "#777" : S[h.status][0]}}">${{esc(h.verdict || S[h.status][2])}}</div>
      <div class="btns">
        <button data-copy="${{esc(h.addr)}}">📋 Copy</button>
        ${{h.city}}
        ${{h.np ? `<a href="https://honolulu.my.site.com/s/global-search/${{encodeURIComponent(h.np)}}" target="_blank"`
          + ` title="All permits on this lot in the City's new permit system">🆕 Permits</a>` : ""}}
        <a href="${{esc(h.go)}}" target="_blank">🧭 Go</a>
      </div>
      ${{D.knock && (h.status === "nobat" || VIS.has(h.status)) ? `<div class="btns2">`
        + Object.entries(OUT).map(([o, lab]) => `<button data-visit="${{o}}" class="${{h.status === o ? "on" : ""}}"`
          + ` title="${{h.status === o ? "Tap again to take it back" : ""}}">${{lab}}</button>`).join("") + `</div>` : ""}}
      ${{h.visits && h.visits.length ? `<div class="last">Last: ${{OUT[h.visits[h.visits.length - 1].o]}} · `
        + `${{when(h.visits[h.visits.length - 1].at)}}${{h.visits.length > 1 ? ` · ${{h.visits.length}} visits` : ""}}</div>` : ""}}
      ${{h.phones ? phonesHTML(h.phones) : ""}}
      ${{notesHTML(h)}}
      ${{D.knock ? `<div class="btns2"><button data-note>💬 ${{h._noting ? "Cancel" : "Add note"}}</button>`
        + (D.phone && h.status === "nothome" && !h.phones ? `<button data-phone>📞 Find phone</button>` : "") + `</div>` : ""}}
      ${{h._noting ? `<div class="noteform"><textarea placeholder="e.g. Talk to wife, come back after 5"></textarea>`
        + `<button data-savenote>Save</button></div>` : ""}}
      ${{h.details ? `<details><summary>Permit details</summary>${{h.details}}</details>` : ""}}
    </div>
  </div>`;
let cur = -1, quiet = false;
function drawList() {{
  let idx;
  if (!D.follow) idx = H.map((h, i) => i).filter(i => !hidden.has(H[i].status));
  else {{
    const vb = map.getBounds(), c = map.getCenter();
    idx = H.map((h, i) => i).filter(i => H[i].lat != null && !hidden.has(H[i].status) && vb.contains([H[i].lat, H[i].lon]));
    const all = idx.length;
    idx = idx.map(i => [map.distance(c, [H[i].lat, H[i].lon]), i]).sort((a, b) => a[0] - b[0]).slice(0, FOLLOW_MAX).map(x => x[1]);
    if (cur >= 0 && !idx.includes(cur)) idx.unshift(cur);
    var head = `<div id="lhead">${{all ? all.toLocaleString() + " home" + (all === 1 ? "" : "s") + " on the map"
      + (all > FOLLOW_MAX ? ` · the ${{FOLLOW_MAX}} nearest the middle (zoom in to narrow it)` : "")
      : "No homes here with these colors. Move the map, or tap a color above to show it."}}</div>`;
  }}
  list.innerHTML = (head || "") + (idx.length ? idx.map((i, k) => itemHTML(H[i], i, D.follow ? k + 1 : i + 1)).join("")
                                   : D.follow ? "" : `<div class="empty">No homes to show.</div>`);
}}
function refresh(i) {{  // redraw one home's entry where it is
  const el = document.getElementById("it" + i);
  if (el) el.outerHTML = itemHTML(H[i], i, +el.dataset.n);
}}
const typing = () => [...list.querySelectorAll("textarea")].some(t => t.value.trim());
let redraw;
if (D.follow) map.on("moveend", () => {{
  if (quiet) {{ quiet = false; return; }}
  clearTimeout(redraw); redraw = setTimeout(() => typing() || drawList(), 150);
}});

list.addEventListener("click", e => {{
  const cp = e.target.closest("button[data-copy]");
  if (cp) return copy(cp);
  const it = e.target.closest(".item"), i = it ? +it.dataset.i : -1, h = H[i];
  const vb = e.target.closest("button[data-visit]");
  if (vb) {{
    const was = h.status, o = vb.dataset.visit;
    vb.disabled = true;
    Saved.visit(h, was === o ? null : o).then(now => {{
      h.status = now;
      refresh(i);
      marks[i]?.setStyle({{...base(h), fillColor: S[now][0], radius: i === cur ? R + 5 : R}});
      const lm = labels[i];
      if (lm) {{ const op = lm.options.icon.options;
        lm.setIcon(L.divIcon({{...op, html: op.html.replace(S[was][0], S[now][0])}})); }}
      drawKey(); applyFilter(false); placeLabels();
    }}, () => {{ vb.disabled = false; alert("Couldn't save that. Check your connection and try again."); }});
    return;
  }}
  if (e.target.closest("button[data-note]")) {{
    h._noting = !h._noting; refresh(i);
    if (h._noting) document.querySelector(`#it${{i}} textarea`)?.focus();
    return;
  }}
  const sv = e.target.closest("button[data-savenote]");
  if (sv) {{
    const text = document.querySelector(`#it${{i}} textarea`).value.trim();
    if (!text) return;
    sv.disabled = true;
    Saved.note(h, text).then(() => {{ h._noting = false; refresh(i); }},
      () => {{ sv.disabled = false; alert("Couldn't save the note. Check your connection and try again."); }});
    return;
  }}
  const dn = e.target.closest("[data-delnote]");
  if (dn) {{
    e.preventDefault();
    if (!confirm("Delete this note?")) return;
    Saved.note(h, +dn.dataset.delnote).then(() => refresh(i), () => alert("Couldn't delete it. Try again."));
    return;
  }}
  const pb = e.target.closest("button[data-phone]");
  if (pb) {{
    if (!confirm(`Look up the phone numbers for ${{h.addr}}? Uses about 7¢ of BatchData credit.`)) return;
    pb.disabled = true; pb.textContent = "Looking up…";
    window.parent.postMessage({{osl: "phone", key: h.key, n: Date.now()}}, "*");  // brand.py's bridge does the lookup
    return;
  }}
  if (e.target.closest("a,button,form,details,textarea")) return;   // the buttons do their own thing
  if (it) select(i, "list");
}});
if (!D.follow) {{
  list.addEventListener("scroll", () => store.setItem("fm_scroll", JSON.stringify({{sig: D.sig, y: list.scrollTop}})));
}}

function select(i, from) {{
  if (cur >= 0) {{
    document.getElementById("it" + cur)?.classList.remove("sel");
    marks[cur]?.setStyle({{radius: R, ...base(H[cur])}});
  }}
  cur = i; store.setItem("fm_sel", JSON.stringify({{sig: D.sig, i}}));
  placeLabels();
  if (D.follow && !document.getElementById("it" + i)) drawList();
  const it = document.getElementById("it" + i); it?.classList.add("sel");
  const m = marks[i];
  if (m) {{
    m.setStyle({{radius: R + 5, color: "#111", weight: 4, dashArray: null}}); m.bringToFront();
    if (from === "list") {{ quiet = D.follow; map.panTo(m.getLatLng(), {{animate: true}}); }}
    m.openTooltip();
  }}
  if ((from === "map" || from === "find") && it) list.scrollTo({{top: it.offsetTop - list.offsetTop - 6, behavior: "smooth"}});
}}

function applyFilter(redrawList = true) {{
  H.forEach((h, i) => {{
    const m = marks[i]; if (!m) return;
    const off = hidden.has(h.status), on = map.hasLayer(m);
    if (off && on) map.removeLayer(m); else if (!off && !on) m.addTo(map);
  }});
  if (redrawList) drawList();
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
const sc = JSON.parse(store.getItem("fm_scroll") || "null");
if (!D.follow && sc && sc.sig === D.sig) list.scrollTop = sc.y;
const ss = JSON.parse(store.getItem("fm_sel") || "null");
if (ss && ss.sig === D.sig && ss.i < H.length) select(ss.i, "restore");
}}
boot();
</script></body></html>""", height=height)
