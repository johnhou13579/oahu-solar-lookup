"""Quick Check: paste an address (or a few) and read DPP's own permit descriptions, battery words highlighted.
Built for a phone: one box, one button, one card per address."""
from __future__ import annotations

import html
import re

import streamlit as st

from .. import config as C
from .. import dpp
from ..normalize import parse_address
from . import common as U

MAX_ADDRESSES = 25

CSS = """
<style>
.qc-v {font-size:1.1rem; font-weight:700; margin:0 0 .1rem}
.qc-s {font-size:.92rem; color:#333; margin:0 0 .35rem}
.qc-p {border-left:3px solid #2e7d32; padding:.15rem .5rem; margin:.2rem 0; font-size:.88rem; line-height:1.35;
       color:#222; word-wrap:break-word}
.qc-p.bat {border-left-color:#1565c0}
.qc-p.other {border-left-color:#bbb; color:#444}
.qc-d {color:#777; font-size:.8rem; white-space:nowrap}
mark.bat {background:#ffe066; padding:0 2px; font-weight:700}
mark.pv {background:#d7efd8; padding:0 1px}
.qc-brand {background:#ffe0b2; color:#7a3e00; font-weight:700; padding:0 6px; border-radius:9px}
.block-container {padding-left:.8rem; padding-right:.8rem}
</style>
"""


@st.cache_data(ttl=24 * 3600, show_spinner=False)
def _dpp_by_tmk(tmk: str):
    permits, url = dpp.fetch_permits_by_tmk(tmk)
    return [p.__dict__ for p in permits], url


@st.cache_data(ttl=24 * 3600, show_spinner=False)
def _dpp_tmk_for_address(house: str, street: str):
    return dpp.find_tmk_by_address(house, street)


def _highlight(text: str) -> str:
    t = html.escape(text)
    t = dpp.BATTERY_RE.sub(lambda m: f"<mark class='bat'>{m.group(0)}</mark>", t)
    t = re.sub(r"(?<![\w>])(" + dpp.PV_RE.pattern + r")", lambda m: f"<mark class='pv'>{m.group(0)}</mark>", t,
               flags=re.I)
    return t


def _installers(app_nos: list[str]) -> dict[str, str]:
    """Contractor (installer) per application number, from the local permit data (DPP's page doesn't show it)."""
    app_nos = [a for a in app_nos if a]
    if not app_nos:
        return {}
    q = f"SELECT app_no, contractor_name FROM permits WHERE app_no IN ({','.join('?' * len(app_nos))})"
    return {a: (c or "").replace("NONE, ", "").strip() for a, c in U.permits_con().execute(q, app_nos) if c}


def _is_brand(name: str) -> bool:
    return any(b in (name or "").upper() for b in C.YOUR_BRANDS)


def _installer_html(name: str) -> str:
    if not name or name.upper() == "NONE":
        return ""
    e = html.escape(name)
    return f"<span class='qc-brand'>{e}</span>" if _is_brand(name) else e


def short_desc(desc: str) -> str:
    """Description without the equipment spec sheet (model numbers, inverter counts), unless the battery
    wording is only in that part."""
    d = dpp.clean_description(desc)
    cut = re.search(r"[\s;]+(?:PV\s+Mfr|PV MODULE COUNT|Inverter Mfr|PV INVERTER COUNT|# of PV)", d, re.I)
    if cut and not dpp.BATTERY_RE.search(d[cut.start():]):
        d = d[:cut.start()]
    return d.strip(" ;,.") or "(no description)"


def _month(p: dpp.DPPPermit) -> str:
    m = re.match(r"([A-Z][a-z]{2})\w* \d{1,2}, (\d{4})", p.issued or p.created or "")
    return f"{m.group(1)} {m.group(2)}" if m else (p.issued or p.created or "")


def _year(p: dpp.DPPPermit) -> str:
    return (p.issued or p.created or "")[-4:]


def _short_installer(name: str) -> str:
    for b in C.YOUR_BRANDS:
        if b in (name or "").upper():
            return b.title()
    return " ".join((name or "").title().split()[:3])


def _permit_line(p: dpp.DPPPermit, cls: str = "") -> str:
    note = "" if p.status in ("Permit application closed", "Completed", "Converted") else f" · {p.status.lower()}"
    return (f"<div class='qc-p {cls}'><span class='qc-d'>{html.escape(_month(p))}</span> · "
            f"{_highlight(short_desc(p.description))}<span class='qc-d'>{html.escape(note)}</span></div>")


def _permits_button(dpp_url: str, tmk: str, style: str) -> str:
    """The home's page on DPP's old site; without one (that site is down), the lot's permits on the City's new site."""
    if dpp_url:
        return dpp.permits_tab_form(dpp_url, "🏛 City permits", style)
    if tmk:
        from ..portal import SITE
        return f'<a href="{SITE}/s/global-search/{html.escape(tmk)}" target="_blank" style="{style}">🏛 City permits</a>'
    return ""


def _actions(addr: str, directions: str, dpp_url: str = "", tmk: str = ""):
    """Copy-address + Directions side by side (an HTML strip so they stay on one row on a phone).
    Copy falls back to execCommand so it works over plain http too."""
    import json
    import streamlit.components.v1 as components
    btn = ("flex:1;padding:.5rem .2rem;white-space:nowrap;border:1px solid #ccc;border-radius:8px;background:#fff;color:#222;"
           "font:500 13.5px system-ui,sans-serif;text-align:center;text-decoration:none;cursor:pointer")
    components.html(f"""
<div style="display:flex;gap:6px;margin:0">
  <button id="c" style="{btn}">📋 Copy</button>
  {_permits_button(dpp_url, tmk, btn)}
  <a href="{html.escape(directions)}" target="_blank" style="{btn}">🧭 Directions</a>
</div>
<script>
const t = {json.dumps(addr)}; const b = document.getElementById("c");
b.onclick = async () => {{
  let ok = false;
  try {{ await navigator.clipboard.writeText(t); ok = true; }} catch (e) {{}}
  if (!ok) {{ const a = document.createElement("textarea"); a.value = t; a.style.position = "fixed";
    a.style.opacity = "0"; document.body.appendChild(a); a.focus(); a.select(); a.setSelectionRange(0, 999);
    try {{ ok = document.execCommand("copy"); }} catch (e) {{}} a.remove(); }}
  b.textContent = ok ? "✓ Copied" : "Long-press";
  setTimeout(() => b.textContent = "📋 Copy", 2000);
}};
</script>""", height=44)


def linked_apps(property_key: str) -> set[str]:
    """Application numbers the local data links to this home (its own job location, not a neighbour's)."""
    q = ("SELECT p.app_no FROM permits p JOIN property_permits pp USING (objectid) "
         "WHERE pp.property_key = ? AND pp.shared_link = 0")
    return {a for (a,) in U.permits_con().execute(q, (property_key,)) if a}


def _permit_name(permits) -> tuple[str, str]:
    """(name, year) on the home's most recent permit that starts with one. That is whoever applied back then:
    the house may have been sold since, so it's shown only as a note under the current owners."""
    from datetime import datetime

    def when(p):
        try:
            return datetime.strptime((p.created or "").strip(), "%b %d, %Y")
        except ValueError:
            return datetime.min
    for p in sorted(permits, key=when, reverse=True):
        n = dpp.owner_name(p.description)
        if n:
            return n, _year(p)
    return "", ""


@st.cache_data(ttl=24 * 3600, show_spinner=False)
def _dpp_owners(url: str) -> list[tuple[str, str]]:
    """Current owners of record (City Owners tab). [] if it can't be read: a name is a nice-to-have, never a
    reason to fail a battery check."""
    from .. import checks as K
    saved = K.owners(url)  # read during an earlier area check
    if saved is not None:
        return saved
    try:
        return dpp.fetch_owners(url)
    except Exception:
        return []


def who(c: dict, house: str = "", crowded: bool = False) -> tuple[str, str]:
    """(owners line, note) for a home card. Owners come from the City's property record (current); on lots with
    several homes or many owners (condos) only owners whose address has this house number are kept. The note
    says when the solar-era permit was filed under someone else (likely sold since)."""
    owners = _dpp_owners(c["url"]) if c.get("url") else []
    if crowded or len(owners) > 4:
        mine = [n for n, a in owners if house and re.match(rf"^{re.escape(house)}\b", a or "")]
        owners = [(n, "") for n in mine]
    names = [n for n, _ in owners][:4]
    line = ", ".join(names)
    pn, py = c.get("permit_name", ""), c.get("permit_name_year", "")
    note = ""
    if pn:
        last = pn.split()[-1].lower()
        if not names:
            line = pn + (f" (on {py} permit)" if py else "")
        elif not any(last in n.lower().split() for n in names):
            note = f"{py + ' ' if py else ''}permit under {pn} — sold since?"
    return line, note


def _who_html(c: dict, house: str) -> str:
    line, note = who(c, house)
    return ((f"<div class='qc-s'>👤 {html.escape(line)}</div>" if line else "")
            + (f"<div class='qc-d'>{html.escape(note)}</div>" if note else ""))


def build_card(permits_d: list[dict], url: str, own_apps: set[str] | None = None) -> dict:
    """Pieces of a home card from DPP permits: verdict, summary bits, solar/battery lines, full list."""
    from datetime import date
    all_p = [dpp.DPPPermit(**d) for d in permits_d]
    mine = all_p if own_apps is None else [p for p in all_p if p.application_no in own_apps]
    inst = _installers([p.application_no for p in all_p])
    solar = sorted([p for p in mine if p.mentions_pv or p.mentions_battery], key=_year)
    live = [p for p in solar if p.status != "Permit revoked"] or solar
    bat = [p for p in mine if p.mentions_battery]
    if bat:
        emoji, verdict = "🔋", "Battery on record · " + ", ".join(sorted({_year(p) for p in bat}))
    elif solar:
        emoji, verdict = "☀️", "No battery on record"
    else:
        emoji, verdict = "⚪", "No solar on record"
    bits = []
    if live:
        first = min(live, key=lambda p: _year(p) or "9999")
        who = next((inst.get(p.application_no) for p in live if inst.get(p.application_no)), "")
        y = _year(first)
        label = html.escape(f"{_short_installer(who)} {y}".strip())
        bits.append(f"⭐ <span class='qc-brand'>{label}</span>" if _is_brand(who) else label)
        counts = [c for c in (dpp.panel_count(p.description) for p in live) if c]
        if counts:
            bits.append(f"{counts[-1]} panels")
        if y.isdigit():
            bits.append(f"{date.today().year - int(y)} yrs")
    lines = "".join(_permit_line(p, "bat" if p.mentions_battery else "") for p in solar)
    full = "".join(_permit_line(p, "other" if p not in solar else ("bat" if p.mentions_battery else ""))
                   + (f"<div class='qc-d' style='margin:-.1rem 0 .3rem .6rem'>"
                      f"{html.escape(p.application_no or p.permit_no)} · "
                      f"{html.escape(_short_installer(inst.get(p.application_no, '')))}</div>")
                   for p in all_p)
    return {"emoji": emoji, "verdict": verdict, "bits": bits, "lines": lines, "full": full,
            "n_all": len(all_p), "has_solar": bool(solar), "url": url,
            **dict(zip(("permit_name", "permit_name_year"), _permit_name(mine)))}


def _check_one(addr: str, tmk: str = "", compact: bool = False, own_apps: set[str] | None = None,
               show_address: bool = True, extra: str = "", directions: str = ""):
    """One tight card: verdict · one summary line · the solar/battery permits (one line each) · buttons."""
    import urllib.parse
    a = parse_address(addr)
    shown = a.display if a.valid else addr
    with st.container(border=show_address):
        if show_address:
            st.markdown(f"**{html.escape(shown)}**")
        if not a.valid:
            st.warning("Couldn't read a house number and street from this line.")
            return
        if not tmk:
            r = U.matcher().match_one(addr)
            prop = r.property or {}
            tmk = (prop.get("geo_tmk") or (prop.get("tmks") or "").split(",")[0] or "").strip()
        try:
            if not tmk:
                tmk, _others = _dpp_tmk_for_address(a.house, a.street)
            permits_d, url = _dpp_by_tmk(tmk)
            c = build_card(permits_d, url, own_apps)
        except Exception as e:  # network or page-layout problem: answer from saved data, and say so plainly
            from . import saved
            prop = U.matcher().match_one(addr).property
            if not prop:
                st.error(f"Couldn't read the City's site for this address ({e}), and the saved permit data has no "
                         "exact match for it.")
                st.link_button("Open DPP property search", dpp.SEARCH_URL)
                return
            c, url = saved.saved_card(prop), ""
            st.caption(f"⚠️ {saved.source_note()}. Live check failed: {e}.")
        bits = c["bits"] + ([html.escape(extra)] if extra else [])
        st.markdown(f"<div class='qc-v'>{c['emoji']} {c['verdict']}</div>"
                    + _who_html(c, (a.house if a.valid else "")) 
                    + (f"<div class='qc-s'>{' · '.join(bits)}</div>" if bits else "") + c["lines"],
                    unsafe_allow_html=True)
        _actions(shown, directions or "https://www.google.com/maps/dir/?api=1&destination="
                 + urllib.parse.quote(f"{shown}, HI"), url, tmk)
        label = f"All permits on this parcel ({c['n_all']})" if c["n_all"] else "No permits listed by the City"
        if not url:  # saved data covers this home only, not the whole parcel
            label = f"Saved permits for this home ({c['n_all']})"
        with st.expander(label, expanded=not c["has_solar"] and not compact and bool(c["n_all"])):
            st.markdown(c["full"], unsafe_allow_html=True)


def quick_page():
    st.markdown(CSS, unsafe_allow_html=True)
    st.markdown("### 🔋 Quick Battery Check")
    # A link like  http://<computer>:8501/?a=87-890%20Hakeakea%20St  checks that address right away
    # (for a phone shortcut that sends the copied Terros address).
    qa = st.query_params.get("a")
    if qa and st.session_state.get("qc_from_link") != qa:
        st.session_state["qc_from_link"] = qa
        old = st.session_state.get("qc_text", "")
        st.session_state["qc_text"] = (old + "\n" if old.strip() else "") + qa.replace(";", "\n")
    text = st.text_area("Addresses", key="qc_text", height=110, label_visibility="collapsed",
                        placeholder="Paste an address from Terros. Paste the next one on a new line — "
                                    "each is checked as soon as you leave this box.")
    c1, c2 = st.columns([3, 1])
    c1.button("Check", type="primary", width="stretch")       # any rerun checks; the button is just a tap target
    c2.button("Clear", width="stretch", on_click=lambda: st.session_state.update(qc_text=""))
    lines = list(dict.fromkeys(l.strip() for l in (text or "").splitlines() if l.strip()))
    if len(lines) > MAX_ADDRESSES:
        st.caption(f"Showing the {MAX_ADDRESSES} most recent addresses (each one asks the DPP website).")
    lines = lines[-MAX_ADDRESSES:]
    if not lines:
        st.caption("Shows the City's own permit descriptions (DPP, through July 2025) with battery words "
                   "highlighted, and the installer. ⭐ = " + " / ".join(b.title() for b in C.YOUR_BRANDS) + ".")
        return
    for addr in reversed(lines):          # newest paste on top
        with st.spinner(f"Checking {addr}…"):
            _check_one(addr)
