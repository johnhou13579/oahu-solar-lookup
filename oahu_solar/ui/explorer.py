"""Property explorer: filters + Table / Map / Split views + details panel + bulk actions.

Used by both the Lookup results and the Saved Properties page so that table, map and
details always operate on the same filtered data and persist edits to tracker.db.
"""
from __future__ import annotations

import pandas as pd
import streamlit as st

from .. import config as C
from .. import tracker as T
from ..lookup import LookupResult
from . import common as U
from .mapview import render_map


# --------------------------------------------------------------------------- operations
def recheck(uids: list[str]) -> int:
    con = U.tracker_con()
    m = U.matcher()
    n = 0
    for uid in uids:
        p = T.get_property(con, uid)
        if not p:
            continue
        if p.get("matched_property_key") and (p.get("match_note") or "").startswith("User-selected"):
            prop = m.get_property(p["matched_property_key"])
            res = LookupResult(position=0, input_address=p["input_address"], normalized_input=p["normalized_input"],
                               match_confidence=p["match_confidence"], match_note=p["match_note"], property=prop)
            if prop is None:
                res = m.match_one(p["input_address"])
        else:
            res = m.match_one(p["input_address"])
        T.refresh_property(con, uid, res, U.coverage_label())
        n += 1
    return n


def choose_candidate(uid: str, candidate_key: str, original_input: str):
    m = U.matcher()
    prop = m.get_property(candidate_key)
    res = LookupResult(position=0, input_address=original_input, normalized_input=prop["display_address"],
                       match_confidence=C.MATCH_NORMALIZED,
                       match_note=f"User-selected from suggested matches for '{original_input}'", property=prop)
    return T.refresh_property(U.tracker_con(), uid, res, U.coverage_label())


def edit_address(uid: str, new_address: str) -> str:
    res = U.matcher().match_one(new_address)
    con = U.tracker_con()
    con.execute("UPDATE properties SET input_address=? WHERE property_uid=?", (new_address, uid))
    return T.refresh_property(con, uid, res, U.coverage_label())


# --------------------------------------------------------------------------- details panel
def details_panel(uid: str, key: str):
    con = U.tracker_con()
    p = T.get_property(con, uid)
    if not p:
        st.info("This property is no longer in your saved properties (it was removed). Search it again to re-add it.")
        return
    tags = [r[0] for r in con.execute("SELECT tag FROM property_tags WHERE property_uid=? ORDER BY tag", (uid,))]
    member = {r[0] for r in con.execute("SELECT list_id FROM list_members WHERE property_uid=?", (uid,))}
    cls = p.get("classification") or C.CLS_NOT_FOUND
    st.markdown(f"### {U.CLASS_DOT.get(cls, '')} {p.get('display_address') or p['input_address']}")
    st.markdown(f"**{cls}** · Match: **{p.get('match_confidence')}** · Submitted as: `{p['input_address']}`")
    if p.get("match_note"):
        st.caption(p["match_note"])
    flags = U.json.loads(p.get("review_flags") or "[]")
    for f in flags:
        st.warning(f"Manual review: {f}")

    links = U.nav_links(p)
    st.markdown(f"[📍 Google Maps]({links['google']}) · [🍎 Apple Maps]({links['apple']}) · "
                f"[🧭 Directions]({links['directions']}) · [DPP property search]({C.DPP_PROPERTY_SEARCH})"
                + ("" if p.get("geocode_status") == C.GEO_VERIFIED else
                   f"  \n*Location: {p.get('geocode_status')} — {p.get('coord_source') or 'not verified; links use the full address'}*"))

    c1, c2, c3, c4 = st.columns(4)
    fy = U.year(p.get("first_solar_date"))
    c1.metric("Solar", p.get("solar_status") or "—")
    c2.metric("Battery", p.get("battery_status") or "—")
    c3.metric("First solar permit", fy or "—")
    from ..lookup import solar_age_years
    age = solar_age_years(p.get("first_solar_date"))
    c4.metric("Solar age", f"{age} yrs" if age is not None else "—")
    st.caption(f"Contractor: {p.get('solar_contractor') or '—'} · Solar permit status: "
               f"{p.get('solar_permit_status') or '—'} · {p.get('coverage_label') or ''}")

    # unresolved suggestions
    if not p.get("matched_property_key"):
        res = U.matcher().match_one(p["input_address"])
        if res.candidates:
            st.info("This address was not matched automatically. Select the correct property if one of these is right:")
            opts = {c["property_key"]: f"{c['display_address']} — {c['classification']} ({c['n_permits']} permits)"
                    for c in res.candidates}
            choice = st.radio("Suggested properties", list(opts), format_func=opts.get, key=f"{key}_cand_{uid}")
            with st.expander("Preview permit records for the suggestion"):
                U.show_permits(choice, key=f"{key}_candperm_{uid}")
            if st.button("✅ Use this property", key=f"{key}_usecand_{uid}"):
                new_uid = choose_candidate(uid, choice, p["input_address"])
                st.session_state["selected_uid"] = new_uid
                st.rerun()

    # tracking
    with st.form(f"{key}_track_{uid}", border=True):
        st.markdown("**Canvassing & notes** (your data — never overwritten by permit lookups)")
        cc1, cc2 = st.columns(2)
        status = cc1.selectbox("Canvassing status", C.CANVASS_STATUSES,
                               index=C.CANVASS_STATUSES.index(p["canvass_status"]) if p["canvass_status"] in C.CANVASS_STATUSES else 0)
        tag_txt = cc2.text_input("Tags (comma-separated)", ", ".join(tags))
        notes = st.text_area("Notes", p.get("notes") or "", height=90)
        mc1, mc2 = st.columns(2)
        msolar = mc1.selectbox("Manually verified solar", C.MANUAL_EQUIPMENT_VALUES,
                               index=C.MANUAL_EQUIPMENT_VALUES.index(p.get("manual_solar") or "Unknown"))
        mbat = mc2.selectbox("Manually verified battery", C.MANUAL_EQUIPMENT_VALUES,
                             index=C.MANUAL_EQUIPMENT_VALUES.index(p.get("manual_battery") or "Unknown"))
        if st.form_submit_button("💾 Save", type="primary", width="stretch"):
            T.update_tracking(con, uid, canvass_status=status, notes=notes, tags=tag_txt.split(","),
                              manual_solar=msolar if msolar != (p.get("manual_solar") or "Unknown") else None,
                              manual_battery=mbat if mbat != (p.get("manual_battery") or "Unknown") else None)
            st.toast("Saved")
            st.rerun()
    if p.get("manual_verified_at"):
        st.caption(f"Manual equipment info last updated {p['manual_verified_at'][:16]} (kept separate from permit findings).")

    # quick status buttons for mobile canvassing
    st.caption("Quick status")
    qs = st.columns(4)
    for i, s in enumerate(["No answer", "Interested", "Follow-up needed", "Not interested"]):
        if qs[i].button(s, key=f"{key}_qs_{s}_{uid}", width="stretch"):
            T.update_tracking(con, uid, canvass_status=s)
            st.rerun()

    with st.expander("Lists"):
        all_lists = T.lists(con)
        names = {l["list_id"]: l["name"] for l in all_lists}
        chosen = st.multiselect("Member of", list(names), default=[i for i in member if i in names],
                                format_func=names.get, key=f"{key}_lists_{uid}")
        new_name = st.text_input("…or create a new list and add this property", key=f"{key}_newlist_{uid}")
        if st.button("Update lists", key=f"{key}_updlists_{uid}"):
            for lid in set(names) - set(chosen):
                T.remove_from_list(con, lid, [uid])
            for lid in chosen:
                T.add_to_list(con, lid, [uid])
            if new_name.strip():
                T.add_to_list(con, T.create_list(con, new_name), [uid])
            st.rerun()

    with st.expander("Edit address and rerun lookup"):
        na = st.text_input("Corrected address", p["input_address"], key=f"{key}_edit_{uid}")
        if st.button("Rerun lookup", key=f"{key}_editbtn_{uid}"):
            st.session_state["selected_uid"] = edit_address(uid, na)
            st.rerun()

    with st.expander("Correct map position"):
        st.caption(f"Current: {p.get('lat')}, {p.get('lon')} · {p.get('geocode_status')} · {p.get('coord_source') or ''}")
        lc1, lc2 = st.columns(2)
        lat = lc1.number_input("Latitude", value=float(p["lat"] or 21.46), format="%.6f", key=f"{key}_lat_{uid}")
        lon = lc2.number_input("Longitude", value=float(p["lon"] or -157.98), format="%.6f", key=f"{key}_lon_{uid}")
        b1, b2 = st.columns(2)
        if b1.button("Save corrected position", key=f"{key}_savell_{uid}"):
            try:
                T.set_manual_coordinates(con, uid, lat, lon)
                st.rerun()
            except ValueError as e:
                st.error(str(e))
        if p.get("coord_manual") and b2.button("Revert to official parcel location", key=f"{key}_revll_{uid}"):
            T.clear_manual_coordinates(con, uid)
            recheck([uid])
            st.rerun()

    with st.expander("Remove from saved properties"):
        st.caption("Removes only your tracking record. Government permit records are not affected; "
                   "searching the address again re-adds it.")
        if st.checkbox("Yes, remove this property", key=f"{key}_rmc_{uid}") and \
                st.button("Remove", key=f"{key}_rm_{uid}", type="secondary"):
            T.delete_properties(con, [uid])
            st.session_state.pop("selected_uid", None)
            st.rerun()

    st.markdown("#### Permit records (source data)")
    if p.get("matched_property_key"):
        U.show_permits(p["matched_property_key"], key=f"{key}_perm_{uid}")
    else:
        st.caption("No property selected in the permit database for this address.")


# --------------------------------------------------------------------------- bulk actions
def bulk_actions(uids: list[str], df: pd.DataFrame, key: str, label: str):
    if not uids:
        return
    con = U.tracker_con()
    st.markdown(f"**{len(uids)} {label}**")
    c1, c2, c3, c4 = st.columns([2, 1, 1, 1])
    all_lists = T.lists(con)
    opts = ["➕ New list…"] + [l["name"] for l in all_lists]
    target = c1.selectbox("Add to list", opts, key=f"{key}_bl", label_visibility="collapsed")
    new_name = c1.text_input("New list name", key=f"{key}_bln", label_visibility="collapsed",
                             placeholder="New list name") if target == opts[0] else ""
    if c2.button("Add to list", key=f"{key}_bla", width="stretch"):
        lid = T.create_list(con, new_name) if target == opts[0] else next(l["list_id"] for l in all_lists if l["name"] == target)
        T.add_to_list(con, lid, uids)
        st.toast(f"Added {len(uids)} to list")
        st.rerun()
    if c3.button("Recheck", key=f"{key}_brc", width="stretch"):
        with st.spinner("Rechecking against local permit database…"):
            n = recheck(uids)
        st.toast(f"Rechecked {n}")
        st.rerun()
    sel_df = df[df["uid"].isin(uids)]
    c4.download_button("Export CSV", sel_df.drop(columns=["lat", "lon"], errors="ignore").to_csv(index=False).encode(),
                       f"{key}_selected.csv", "text/csv", key=f"{key}_bex", width="stretch")
    with st.popover("🗑 Remove selected from saved"):
        st.caption("Removes tracking records only; permit data is untouched.")
        if st.checkbox(f"Confirm removing {len(uids)} properties", key=f"{key}_brmc") and \
                st.button("Remove", key=f"{key}_brm"):
            T.delete_properties(con, uids)
            st.rerun()


# --------------------------------------------------------------------------- explorer
def explorer(df_all: pd.DataFrame, key: str, default_view: str = "Table", map_excludes_dnc: bool = True,
             page_size: int | None = None):
    df = U.filter_panel(df_all, key)
    st.caption(f"Showing {len(df):,} of {len(df_all):,}")
    st.markdown(U.legend_html(), unsafe_allow_html=True)
    view = st.segmented_control("View", ["Table", "Map", "Split"], default=default_view, key=f"{key}_view",
                                label_visibility="collapsed") or default_view

    selected_rows: list[str] = []
    drawn: list[str] = st.session_state.get(f"{key}_drawn", [])

    def table(container, data):
        shown = data
        if page_size and len(data) > page_size:
            pages = (len(data) - 1) // page_size + 1
            pg = container.number_input(f"Page (of {pages})", 1, pages, 1, key=f"{key}_page")
            shown = data.iloc[(pg - 1) * page_size: pg * page_size]
        container.caption("☑ Select a row to locate it on the map and open its actual permit records below.")
        ev = container.dataframe(U.style_table(shown), hide_index=True, width="stretch",
                                 column_config=U.column_config(), on_select="rerun", selection_mode="multi-row",
                                 key=f"{key}_tbl_{len(shown)}", height=min(38 + 35 * len(shown), 560), placeholder="—")
        rows = ev.selection.rows if ev is not None and hasattr(ev, "selection") else []
        return [shown.iloc[i]["uid"] for i in rows if i < len(shown)]

    def the_map(container, data):
        with container:
            mdata = data[data["Canvass status"] != "Do not contact"] if (
                map_excludes_dnc and not st.session_state.get(f"{key}_showdnc")) else data
            st.toggle("Include 'Do not contact' on map", key=f"{key}_showdnc")
            res = render_map(mdata, key, U.coverage_label(), height=560 if view == "Split" else 650)
        if res["clicked_uid"]:
            st.session_state["selected_uid"] = res["clicked_uid"]
            st.session_state[f"{key}_focus"] = None
            st.rerun()
        if res["drawn_uids"] is not None:
            st.session_state[f"{key}_drawn"] = res["drawn_uids"]
            st.rerun()

    if view == "Table":
        selected_rows = table(st, df)
    elif view == "Map":
        the_map(st.container(), df)
    else:
        left, right = st.columns([1.05, 1])
        selected_rows = table(left, df)
        the_map(right, df)

    # table selection -> selected property (only when the table selection changes)
    prev = st.session_state.get(f"{key}_prevsel")
    if selected_rows != prev:
        st.session_state[f"{key}_prevsel"] = selected_rows
        if selected_rows:
            st.session_state["selected_uid"] = selected_rows[-1]
            st.session_state[f"{key}_focus"] = selected_rows[-1]
            if view == "Split":
                st.rerun()

    bulk_actions(selected_rows, df, f"{key}_sel", "selected in table")
    if drawn:
        bulk_actions(drawn, df_all, f"{key}_drawsel", "inside the drawn area")
        if st.button("Clear drawn selection", key=f"{key}_cleardraw"):
            st.session_state[f"{key}_drawn"] = []
            st.rerun()

    if view != "Table":
        unm = df[df["lat"].isna()]
        if len(unm):
            with st.expander(f"Unmapped properties ({len(unm)}) — no reliable coordinates"):
                st.dataframe(unm[["Address", "Matched address", "Classification", "Location"]], hide_index=True,
                             width="stretch")

    sel = st.session_state.get("selected_uid")
    if sel and sel in set(df_all["uid"]):
        st.divider()
        details_panel(sel, key)
    return df
