"""Streamlit pages."""
from __future__ import annotations

import io
import json
import time
from pathlib import Path

import pandas as pd
import streamlit as st

from .. import config as C
from .. import tracker as T
from ..geocode import geocode_pending
from ..normalize import exact_form, parse_address
from . import common as U
from .explorer import explorer, recheck

MAX_ADDRESSES = 5000


# =========================================================================== Lookup
def _clear_input():
    st.session_state["addr_input"] = ""
    st.session_state.pop("current_search_id", None)
    st.session_state.pop("selected_uid", None)


def _addresses_from_text(text: str) -> list[str]:
    return [ln.strip() for ln in (text or "").splitlines() if ln.strip()]


def lookup_page():
    U.page_header(C.APP_TITLE, "Paste Oahu addresses (one per line) to check historical solar PV and battery permits.")
    con = U.tracker_con()

    st.text_area("Addresses — one per line", key="addr_input", height=220,
                 placeholder="91-123 Example Street\n92-456 Example Avenue, Kapolei, HI 96707\n94-789 Example Pl Unit 5")
    up = st.file_uploader("…or upload a CSV of addresses", type=["csv", "txt"], key="csv_up")
    upload_addrs: list[str] = []
    if up is not None:
        try:
            raw = up.getvalue().decode("utf-8-sig", errors="replace")
            df = pd.read_csv(io.StringIO(raw), dtype=str, keep_default_na=False)
            guess = next((c for c in df.columns if "address" in c.lower()), df.columns[0])
            col = st.selectbox("Address column", list(df.columns), index=list(df.columns).index(guess))
            extra = [c for c in df.columns if c.lower() in ("city", "zip", "zipcode", "zip code", "unit")]
            for _, r in df.iterrows():
                a = str(r[col]).strip()
                if a:
                    parts = [a] + [str(r[c]).strip() for c in extra if str(r[c]).strip()]
                    upload_addrs.append(", ".join(parts))
            st.caption(f"{len(upload_addrs)} addresses read from {up.name}"
                       + (f" (appending columns: {', '.join(extra)})" if extra else ""))
        except Exception as e:  # noqa: BLE001
            st.error(f"Could not read CSV: {e}")

    addrs = _addresses_from_text(st.session_state.get("addr_input", "")) + upload_addrs
    keys = [parse_address(a).key or exact_form(a) for a in addrs]
    n_unique = len(set(keys))
    unparsable = [a for a in addrs if not parse_address(a).valid and not a.upper().startswith("TMK")]
    c1, c2, c3 = st.columns(3)
    c1.metric("Addresses", f"{len(addrs):,}")
    c2.metric("Unique properties", f"{n_unique:,}")
    c3.metric("Duplicates", f"{len(addrs) - n_unique:,}")
    if unparsable:
        st.warning(f"{len(unparsable)} line(s) have no recognizable house number + street and will be reported as "
                   f"not found: " + "; ".join(unparsable[:5]) + (" …" if len(unparsable) > 5 else ""))
    if len(addrs) > MAX_ADDRESSES:
        st.error(f"Please submit at most {MAX_ADDRESSES:,} addresses at a time.")

    lists = T.lists(con)
    opts = ["(no list)", "➕ Create new list…"] + [l["name"] for l in lists]
    lc1, lc2 = st.columns(2)
    target = lc1.selectbox("Save these properties to a list (optional)", opts, key="lookup_list")
    new_list = lc2.text_input("New list name", key="lookup_newlist") if target == opts[1] else ""

    b1, b2, _ = st.columns([1, 1, 3])
    go = b1.button("🔎 Search All", type="primary", width="stretch",
                   disabled=not addrs or len(addrs) > MAX_ADDRESSES)
    b2.button("Clear", on_click=_clear_input, width="stretch")

    if go:
        list_id = None
        if target == opts[1] and new_list.strip():
            list_id = T.create_list(con, new_list)
        elif target not in opts[:2]:
            list_id = next(l["list_id"] for l in lists if l["name"] == target)
        t0 = time.perf_counter()
        with st.spinner(f"Searching {len(addrs):,} addresses in the local permit database…"):
            results = U.matcher().match_many(addrs)
            t_match = time.perf_counter() - t0
            retro = sum(1 for r in results if r.property and r.match_confidence in C.RELIABLE_MATCHES
                        and r.property["classification"] == C.CLS_SOLAR_NO_BATTERY and r.duplicate_of is None)
            saved = T.save_lookup(con, results, "\n".join(addrs), U.coverage_label(), list_id=list_id,
                                  duration_s=round(t_match, 3), retrofit_count=retro)
        st.session_state["current_search_id"] = saved["search_id"]
        st.session_state["last_search_timing"] = (t_match, time.perf_counter() - t0, saved)
        st.session_state.pop("selected_uid", None)

    sid = st.session_state.get("current_search_id")
    if sid:
        show_search_results(sid)


def show_search_results(sid: int):
    con = U.tracker_con()
    s = next((x for x in T.searches(con) if x["search_id"] == sid), None)
    if not s:
        st.session_state.pop("current_search_id", None)
        return
    st.divider()
    st.subheader(f"Results — search #{sid}  ·  {s['created_at'][:16].replace('T', ' ')} UTC"
                 + (f"  ·  list: {s['list_name']}" if s.get("list_name") else ""))
    timing = st.session_state.get("last_search_timing")
    if timing and timing[2]["search_id"] == sid:
        st.caption(f"Matched {s['total']:,} addresses in {timing[0]:.2f}s (local database) · "
                   f"{timing[2]['new']} newly saved, {timing[2]['existing']} already saved (tracking data preserved)")
    df = U.search_frame(sid)
    uniq = df[df["Duplicate of #"].isna()]
    matched = uniq["Match confidence"].isin(list(C.RELIABLE_MATCHES))
    m = st.columns(7)
    m[0].metric("Total addresses", f"{len(df):,}")
    m[1].metric("Matched", f"{int(matched.sum()):,}")
    m[2].metric("Solar recorded", f"{int((uniq['Solar'] == 'Recorded').sum()):,}")
    m[3].metric("Battery recorded", f"{int((uniq['Battery'] == 'Recorded').sum()):,}")
    m[4].metric("Solar, no battery record", f"{int((uniq['Classification'] == C.CLS_SOLAR_NO_BATTERY).sum()):,}")
    m[5].metric("No relevant permits", f"{int((uniq['Classification'] == C.CLS_NONE).sum()):,}")
    m[6].metric("Unmatched / ambiguous", f"{int((~matched).sum()):,}")
    if (df["Duplicate of #"].notna()).any():
        st.caption(f"{int(df['Duplicate of #'].notna().sum())} duplicate submission(s) point to an earlier row "
                   f"(see 'Duplicate of #'); they are counted once in the summary.")

    with st.expander("🔋 Battery Retrofit Candidates", expanded=False):
        st.caption("Reliably matched properties with a historical PV installation record, no detected battery "
                   "installation record, and no solar removal record. These are potential opportunities only — "
                   "not confirmed battery absence and not eligibility for any program or incentive.")
        min_age = st.number_input("Minimum solar system age (years)", 0, 30, 10, key=f"retro_min_{sid}")
        cand = uniq[U.is_retrofit(uniq, 0)].copy()
        groups = cand["Age group"].value_counts()
        g = st.columns(4)
        for i, name in enumerate(["10+ years old", "5–9 years old", "Less than 5 years old", "Installation year unknown"]):
            g[i].metric(name, int(groups.get(name, 0)))
        sel = cand[cand["Solar age"].fillna(-1) >= min_age] if min_age else cand
        sel = sel.sort_values("Solar age", ascending=False, na_position="last")
        st.dataframe(sel[["#", "Address", "Matched address", "First solar year", "Solar age", "Age group",
                          "Solar contractor", "Permit status", "Canvass status"]], hide_index=True,
                     width="stretch")
        st.download_button("⬇ Retrofit candidates CSV", sel.drop(columns=["lat", "lon", "uid"]).to_csv(index=False).encode(),
                           f"retrofit_candidates_search{sid}.csv", "text/csv")

    shown = explorer(df, f"s{sid}", default_view="Table")
    st.markdown("##### Export")
    U.exports(df, shown, f"search{sid}")

    # ---- all underlying permit records for verification
    with st.expander("📄 All permit records behind these results (for manual verification)", expanded=len(uniq) <= 50):
        only = st.toggle("Only solar/battery-relevant records", value=True, key=f"allrec_only_{sid}")
        frames = []
        keys = uniq[uniq["property_key"] != ""][["#", "Address", "property_key"]]
        for num, addr, pk in keys.itertuples(index=False, name=None):
            f = U.permits_frame(pk)
            if f.empty:
                continue
            if only:
                f = f[f["Evidence"] != "not solar/battery"]
            f.insert(0, "Submitted address", addr)
            f.insert(0, "#", num)
            frames.append(f)
        if frames:
            allrec = pd.concat(frames, ignore_index=True)
            st.caption(f"{len(allrec):,} records for {len(keys):,} matched properties. Columns 'Proposed use' and "
                       f"'Other work' are the original DPP text; 'Classification reason' explains each decision.")
            st.dataframe(allrec, hide_index=True, width="stretch", height=min(40 + 35 * len(allrec), 600))
            st.download_button("⬇ Permit records CSV", allrec.to_csv(index=False).encode(),
                               f"permit_records_search{sid}.csv", "text/csv", key=f"allrec_dl_{sid}")
        else:
            st.caption("No matching permit records.")


# =========================================================================== Saved
def saved_page():
    U.page_header("Saved Properties", "Every property you have searched, with your canvassing status, notes, tags and lists.")
    con = U.tracker_con()
    rows = T.all_properties(con)
    if not rows:
        st.info("No saved properties yet — searches on the Lookup page are saved automatically.")
        return
    df = U.frame_from_rows(rows)
    c = st.columns(4)
    c[0].metric("Saved properties", f"{len(df):,}")
    c[1].metric("Solar, no battery record", f"{int((df['Classification'] == C.CLS_SOLAR_NO_BATTERY).sum()):,}")
    c[2].metric("Mapped", f"{int(df['lat'].notna().sum()):,}")
    c[3].metric("Lists", len(T.lists(con)))
    shown = explorer(df, "saved", default_view="Table", page_size=200)
    st.markdown("##### Export")
    U.exports(df, shown, "saved_properties")

    st.markdown("##### Maintenance")
    a, b, d = st.columns(3)
    with a.popover("🔄 Recheck all saved properties", width="stretch"):
        st.caption("Re-runs every saved address against the local permit database. Notes, statuses, tags, lists and "
                   "manually verified equipment are preserved.")
        if st.button("Recheck all now", key="recheck_all"):
            with st.spinner("Rechecking…"):
                n = recheck(df["uid"].tolist())
            st.success(f"Rechecked {n} properties")
            st.rerun()
    with b.popover("🗑 Remove all properties in a list", width="stretch"):
        lists = T.lists(con)
        if lists:
            lname = st.selectbox("List", [l["name"] for l in lists], key="rm_list_sel")
            lid = next(l["list_id"] for l in lists if l["name"] == lname)
            if st.checkbox(f"Confirm removing every property in '{lname}' from saved properties", key="rm_list_conf") \
                    and st.button("Remove", key="rm_list_btn"):
                n = T.delete_properties(con, T.list_member_uids(con, lid))
                st.success(f"Removed {n}")
                st.rerun()
        else:
            st.caption("No lists yet.")
    with d.popover("⚠️ Clear all saved properties", width="stretch"):
        st.caption("Deletes all saved properties, notes and tags (lists and search history remain). Permit records "
                   "are not affected. Consider a backup first (Data & Backup page).")
        txt = st.text_input("Type DELETE to confirm", key="clear_all_txt")
        if st.button("Clear all", key="clear_all_btn", disabled=txt != "DELETE"):
            T.clear_all_properties(con)
            st.session_state.pop("selected_uid", None)
            st.rerun()

    pending = df[df["lat"].isna() & df["Location"].isin([C.GEO_PENDING, C.GEO_FAILED])]
    if len(pending):
        with st.expander(f"📍 {len(pending)} saved properties have no official coordinates — optional web geocoding"):
            st.caption("Sends these addresses (only the address text) to OpenStreetMap Nominatim, max 1 request/second "
                       "and 50 per click, results cached permanently. Only house-level results are accepted; "
                       "they are labelled 'Approximate coordinates'. Nothing is sent unless you click.")
            if st.button(f"Geocode up to {min(50, len(pending))} addresses via OpenStreetMap"):
                with st.spinner("Geocoding (1 request/second)…"):
                    stats = geocode_pending(con, pending["uid"].tolist())
                st.success(str(stats))
                st.rerun()


# =========================================================================== Lists
def lists_page():
    U.page_header("Property Lists", "Group saved properties (e.g. Kapolei, Ewa Beach, Older Solar Systems). "
                                    "A property can belong to many lists.")
    con = U.tracker_con()
    with st.form("new_list", clear_on_submit=True):
        c1, c2 = st.columns([3, 1])
        name = c1.text_input("New list name", placeholder="Potential Battery Retrofits")
        if c2.form_submit_button("Create list", width="stretch") and name.strip():
            T.create_list(con, name)
            st.rerun()
    lists = T.lists(con)
    if not lists:
        st.info("No lists yet.")
        return
    props = U.tracker_rows_by_uid()
    for l in lists:
        with st.expander(f"**{l['name']}** — {l['n']} properties"):
            c1, c2 = st.columns([3, 1])
            nn = c1.text_input("Rename", l["name"], key=f"ren_{l['list_id']}")
            if c2.button("Rename", key=f"renb_{l['list_id']}") and nn.strip() and nn != l["name"]:
                T.rename_list(con, l["list_id"], nn)
                st.rerun()
            uids = T.list_member_uids(con, l["list_id"])
            if uids:
                df = U.frame_from_rows([props[u] for u in uids if u in props])
                st.dataframe(df[[" ", "Address", "Matched address", "Classification", "First solar year", "Solar age",
                                 "Canvass status", "Notes"]], hide_index=True, width="stretch")
                st.download_button("⬇ Export list CSV", df.drop(columns=["uid"]).to_csv(index=False).encode(),
                                   f"list_{l['name']}.csv", "text/csv", key=f"lexp_{l['list_id']}")
            st.markdown("**Delete list**")
            also = st.checkbox("Also remove its properties from saved properties", key=f"dlp_{l['list_id']}")
            conf = st.checkbox("Confirm delete", key=f"dlc_{l['list_id']}")
            if st.button("Delete list", key=f"dl_{l['list_id']}", disabled=not conf):
                n = T.delete_list(con, l["list_id"], delete_properties_too=also)
                st.success(f"List deleted{f'; {n} properties removed' if also else '; properties kept'}")
                st.rerun()


# =========================================================================== History
def history_page():
    U.page_header("Search History", "Previous bulk searches. Reopening shows current saved data for those addresses.")
    con = U.tracker_con()
    ss = T.searches(con)
    if not ss:
        st.info("No searches yet.")
        return
    df = pd.DataFrame([{
        "Search": s["search_id"], "Date (UTC)": s["created_at"][:16].replace("T", " "), "List": s.get("list_name") or "",
        "Total": s["total"], "Matched": s["matched"], "Unmatched": s["unmatched"], "Ambiguous/possible": s["ambiguous"],
        "Newly added": s["new_properties"], "Previously saved": s["existing_properties"],
        "Retrofit candidates": s["retrofit_candidates"], "Search time (s)": s["duration_s"],
    } for s in ss])
    st.dataframe(df, hide_index=True, width="stretch")
    c1, c2, c3 = st.columns([2, 1, 1])
    sid = c1.selectbox("Search", [s["search_id"] for s in ss],
                       format_func=lambda i: f"#{i} — {next(s['created_at'][:16] for s in ss if s['search_id'] == i)}")
    if c2.button("Reopen", type="primary", width="stretch"):
        st.session_state["current_search_id"] = sid
        st.session_state.pop("selected_uid", None)
        st.switch_page(st.session_state["_pages"]["lookup"])
    with c3.popover("Delete", width="stretch"):
        st.caption("Deletes the search record only. Saved properties are kept.")
        if st.button(f"Delete search #{sid}", key="del_search"):
            T.delete_search(con, sid)
            if st.session_state.get("current_search_id") == sid:
                st.session_state.pop("current_search_id", None)
            st.rerun()
    s = next(x for x in ss if x["search_id"] == sid)
    with st.expander("Original submitted addresses"):
        st.code(s["raw_input"], language=None)


# =========================================================================== Data & backup
def data_page():
    U.page_header("Data, Coverage & Backup")
    meta = U.permit_meta()
    st.markdown(f"**Source:** [{meta.get('source_name')}]({C.DATASET_LANDING}) — City & County of Honolulu, "
                f"Department of Planning and Permitting (dataset `{C.DATASET_ID}`), static snapshot. "
                f"Coordinates: official Oahu TMK parcels from the [State of Hawaii Statewide GIS Program]({C.PARCEL_LAYER_URL}).")
    show = {k: meta.get(k) for k in ["downloaded_at", "ingested_at", "total_records", "coverage_created_min",
                                     "coverage_created_max", "pv_install_permits", "battery_install_permits",
                                     "combined_pv_battery_permits", "pv_removal_permits", "battery_removal_permits",
                                     "battery_excluded_mentions", "solar_thermal_or_non_pv_solar",
                                     "unclassifiable_records", "unlinkable_permits", "properties", "parcel_centroids",
                                     "csv_sha256"]}
    st.dataframe(pd.DataFrame(show.items(), columns=["Field", "Value"]).astype(str), hide_index=True,
                 width="stretch")
    c1, c2 = st.columns(2)
    c1.markdown("**Property classifications (all permit-database properties)**")
    c1.dataframe(pd.DataFrame(json.loads(meta.get("property_classifications", "{}")).items(),
                              columns=["Classification", "Properties"]), hide_index=True, width="stretch")
    c2.markdown("**Property coordinate status**")
    c2.dataframe(pd.DataFrame(json.loads(meta.get("property_geo_status", "{}")).items(),
                              columns=["Status", "Properties"]), hide_index=True, width="stretch")

    st.markdown("""
**Known limitations**
- The dataset ends June 30, 2025 and is a static snapshot. Newer installs, unpermitted work and equipment changes are not reflected.
- Battery storage is identified only from free-text fields (`proposeduse`, `otherwork`), which often aren't filled in. Many batteries added under PV or electrical permits without that wording **will not be detected**. *No battery record found* does not mean no battery.
- A closed permit (*Permit application closed*) is treated as completed. Issued-but-not-finalized, cancelled and revoked permits are shown as **Uncertain**.
- Some permits list two different addresses (job location vs. the DPP parcel address, e.g. a condo unit vs. the building's main address). The job location is used as the primary address; the other property only gets the permit as a flagged, review-required record.
- Addresses are free text typed by applicants. Clerk notes, lot numbers and model names are stripped during import, but about 0.8% of property addresses are still irregular and may need a manual search.
""")
    st.divider()
    st.subheader("Backup & restore tracker.db")
    st.caption(f"tracker.db: `{C.TRACKER_DB}` — your saved properties, lists, notes, statuses and history. "
               "It is never modified by permit refreshes.")
    con = U.tracker_con()
    if st.button("Create backup now"):
        p = T.backup(con)
        st.success(f"Backup written to {p}")
    path = Path(C.TRACKER_DB)
    if path.exists():
        buf = io.BytesIO()
        tmp = T.backup(con, C.BACKUP_DIR / "tracker-download.db")
        st.download_button("⬇ Download tracker.db backup", tmp.read_bytes(), "tracker-backup.db",
                           "application/octet-stream")
    backups = sorted(C.BACKUP_DIR.glob("tracker-*.db"), reverse=True) if C.BACKUP_DIR.exists() else []
    upload = st.file_uploader("Restore from a backup file", type=["db"], key="restore_up")
    choice = st.selectbox("…or restore a local backup", ["(choose)"] + [b.name for b in backups])
    if st.checkbox("I understand restore replaces current tracker data (a safety copy is made first)"):
        if st.button("Restore"):
            try:
                src = None
                if upload is not None:
                    src = C.BACKUP_DIR / "tracker-uploaded-restore.db"
                    src.write_bytes(upload.getvalue())
                elif choice != "(choose)":
                    src = C.BACKUP_DIR / choice
                if src:
                    U.tracker_con().close()
                    U.tracker_con.clear()
                    T.restore(src)
                    st.success("Restored. Reloading…")
                    st.rerun()
            except Exception as e:  # noqa: BLE001
                st.error(f"Restore failed: {e}")
