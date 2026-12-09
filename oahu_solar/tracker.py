"""tracker.db — the user's saved properties, lists, notes, tags, canvassing, search history.

Completely separate from permits.db: rebuilding/refreshing permit data never touches this
file. Properties are keyed by a stable ``property_uid`` derived from the normalized address
("oahu:91-123|EXAMPLE ST|"), not by database row ids.
"""
from __future__ import annotations

import json
import shutil
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

from . import config as C
from .lookup import LookupResult, property_uid, unmatched_uid

# --------------------------------------------------------------------------- migrations
MIGRATIONS: list[tuple[int, str]] = [
    (1, """
    CREATE TABLE properties (
        property_uid TEXT PRIMARY KEY,
        input_address TEXT NOT NULL,
        normalized_input TEXT,
        matched_property_key TEXT,
        display_address TEXT,
        match_confidence TEXT,
        match_note TEXT,
        -- snapshot of permit findings (refreshed by every lookup / recheck)
        solar_status TEXT, battery_status TEXT, classification TEXT,
        first_solar_date TEXT, latest_solar_date TEXT, latest_battery_date TEXT,
        solar_contractor TEXT, solar_permit_status TEXT, review_flags TEXT,
        n_permits INTEGER, tmks TEXT, coverage_label TEXT,
        -- user tracking data (never overwritten by lookups)
        canvass_status TEXT NOT NULL DEFAULT 'Not visited',
        notes TEXT NOT NULL DEFAULT '',
        manual_solar TEXT NOT NULL DEFAULT 'Unknown',
        manual_battery TEXT NOT NULL DEFAULT 'Unknown',
        manual_verified_at TEXT,
        -- coordinates
        lat REAL, lon REAL, coord_source TEXT, geocode_status TEXT DEFAULT 'Pending geocoding',
        geocode_confidence TEXT, geocoded_at TEXT, verified_tmk TEXT, coord_manual INTEGER DEFAULT 0,
        first_lookup_at TEXT NOT NULL,
        last_lookup_at TEXT NOT NULL
    );
    CREATE INDEX ix_tp_status ON properties(canvass_status);
    CREATE INDEX ix_tp_class ON properties(classification);
    CREATE TABLE property_tags (property_uid TEXT NOT NULL, tag TEXT NOT NULL, PRIMARY KEY (property_uid, tag));
    CREATE TABLE lists (list_id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL UNIQUE, created_at TEXT NOT NULL);
    CREATE TABLE list_members (list_id INTEGER NOT NULL, property_uid TEXT NOT NULL, added_at TEXT NOT NULL,
        PRIMARY KEY (list_id, property_uid));
    CREATE INDEX ix_lm_uid ON list_members(property_uid);
    CREATE TABLE searches (
        search_id INTEGER PRIMARY KEY AUTOINCREMENT, created_at TEXT NOT NULL, list_id INTEGER,
        raw_input TEXT NOT NULL, total INTEGER, matched INTEGER, unmatched INTEGER, ambiguous INTEGER,
        new_properties INTEGER, existing_properties INTEGER, retrofit_candidates INTEGER, duration_s REAL);
    CREATE TABLE search_items (search_id INTEGER NOT NULL, position INTEGER NOT NULL, input_address TEXT,
        property_uid TEXT, match_confidence TEXT, was_new INTEGER, duplicate_of INTEGER,
        PRIMARY KEY (search_id, position));
    CREATE TABLE geocode_cache (address_key TEXT PRIMARY KEY, lat REAL, lon REAL, source TEXT,
        status TEXT, confidence TEXT, created_at TEXT NOT NULL);
    """),
]


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def connect(path: Path | str | None = None) -> sqlite3.Connection:
    path = Path(path or C.TRACKER_DB)
    path.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(path, check_same_thread=False)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys = ON")
    con.execute("PRAGMA journal_mode = WAL")
    migrate(con)
    return con


def migrate(con: sqlite3.Connection) -> int:
    con.execute("CREATE TABLE IF NOT EXISTS schema_version (version INTEGER NOT NULL)")
    row = con.execute("SELECT MAX(version) FROM schema_version").fetchone()
    current = row[0] or 0
    for ver, sql in MIGRATIONS:
        if ver > current:
            con.executescript(sql)
            con.execute("INSERT INTO schema_version VALUES (?)", (ver,))
            current = ver
    con.commit()
    return current


# --------------------------------------------------------------------------- saving lookups
def _snapshot(res: LookupResult, coverage_label: str) -> dict:
    p = res.property or {}
    resolved = res.property is not None
    return {
        "normalized_input": res.normalized_input,
        "matched_property_key": p.get("property_key"),
        "display_address": p.get("display_address") or res.normalized_input or res.input_address,
        "match_confidence": res.match_confidence,
        "match_note": res.match_note,
        "solar_status": p.get("solar_status") if resolved else "Uncertain" if res.candidates else None,
        "battery_status": p.get("battery_status") if resolved else "Uncertain" if res.candidates else None,
        "classification": p.get("classification") if resolved else (
            C.CLS_UNCERTAIN if res.candidates else C.CLS_NOT_FOUND),
        "first_solar_date": p.get("first_solar_date"),
        "latest_solar_date": p.get("latest_solar_date"),
        "latest_battery_date": p.get("latest_battery_date"),
        "solar_contractor": p.get("solar_contractor"),
        "solar_permit_status": p.get("solar_permit_status"),
        "review_flags": json.dumps(p.get("review_flags") or []),
        "n_permits": p.get("n_permits"),
        "tmks": p.get("tmks"),
        "coverage_label": coverage_label,
    }


def uid_for(res: LookupResult) -> str:
    return property_uid(res.property_key) if res.property_key else unmatched_uid(res.input_address)


def save_lookup(con: sqlite3.Connection, results: list[LookupResult], raw_input: str,
                coverage_label: str, list_id: int | None = None, duration_s: float | None = None,
                retrofit_count: int = 0) -> dict:
    """Upsert every unique property; never resets notes/status/tags/manual equipment/coords."""
    ts = now()
    new = existing = 0
    seen_uids = {}
    items = []
    for r in results:
        uid = uid_for(r)
        if r.duplicate_of is not None or uid in seen_uids:
            items.append((r.position, r.input_address, uid, r.match_confidence, 0, r.duplicate_of
                          if r.duplicate_of is not None else seen_uids[uid]))
            continue
        seen_uids[uid] = r.position
        snap = _snapshot(r, coverage_label)
        row = con.execute("SELECT property_uid FROM properties WHERE property_uid = ?", (uid,)).fetchone()
        if row:
            existing += 1
            sets = ", ".join(f"{k} = ?" for k in snap)
            con.execute(f"UPDATE properties SET {sets}, last_lookup_at = ? WHERE property_uid = ?",
                        [*snap.values(), ts, uid])
            was_new = 0
        else:
            new += 1
            cols = ["property_uid", "input_address", *snap.keys(), "first_lookup_at", "last_lookup_at"]
            con.execute(f"INSERT INTO properties ({','.join(cols)}) VALUES ({','.join('?' * len(cols))})",
                        [uid, r.input_address, *snap.values(), ts, ts])
            was_new = 1
        _apply_coords_from_permits(con, uid, r.property)
        if list_id:
            con.execute("INSERT OR IGNORE INTO list_members VALUES (?,?,?)", (list_id, uid, ts))
        items.append((r.position, r.input_address, uid, r.match_confidence, was_new, None))

    matched = sum(1 for r in results if r.property is not None)
    ambiguous = sum(1 for r in results if r.property is None and r.candidates)
    cur = con.execute(
        "INSERT INTO searches (created_at, list_id, raw_input, total, matched, unmatched, ambiguous, "
        "new_properties, existing_properties, retrofit_candidates, duration_s) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
        (ts, list_id, raw_input, len(results), matched, len(results) - matched - ambiguous, ambiguous,
         new, existing, retrofit_count, duration_s))
    sid = cur.lastrowid
    con.executemany("INSERT INTO search_items VALUES (?,?,?,?,?,?,?)", [(sid, *it) for it in items])
    con.commit()
    return {"search_id": sid, "new": new, "existing": existing}


def _apply_coords_from_permits(con, uid: str, prop: dict | None):
    """Copy official parcel coordinates unless the user corrected the marker manually."""
    row = con.execute("SELECT coord_manual, lat FROM properties WHERE property_uid=?", (uid,)).fetchone()
    if not row or row["coord_manual"]:
        return
    if prop is None:
        cached = None
        if row["lat"] is None:
            con.execute("UPDATE properties SET geocode_status = COALESCE(geocode_status, ?) WHERE property_uid=?",
                        (C.GEO_PENDING, uid))
        return cached
    con.execute(
        "UPDATE properties SET lat=?, lon=?, coord_source=?, geocode_status=?, geocode_confidence=?, "
        "geocoded_at=COALESCE(geocoded_at, ?), verified_tmk=? WHERE property_uid=?",
        (prop.get("lat"), prop.get("lon"), prop.get("geo_source"), prop.get("geo_status"),
         prop.get("geo_confidence"), now(), prop.get("geo_tmk") or None, uid))
    con.execute("INSERT OR REPLACE INTO geocode_cache VALUES (?,?,?,?,?,?,?)",
                (prop["property_key"], prop.get("lat"), prop.get("lon"), prop.get("geo_source"),
                 prop.get("geo_status"), prop.get("geo_confidence"), now()))


def refresh_property(con, uid: str, res: LookupResult, coverage_label: str) -> str:
    """Recheck: update permit snapshot; if the uid changes (e.g. a corrected or newly-matched
    address) move all tracking data to the new uid without duplicating."""
    new_uid = uid_for(res)
    snap = _snapshot(res, coverage_label)
    ts = now()
    if new_uid != uid:
        existing = con.execute("SELECT 1 FROM properties WHERE property_uid=?", (new_uid,)).fetchone()
        if existing:
            merge_into(con, uid, new_uid)
        else:
            con.execute("UPDATE properties SET property_uid=?, input_address=? WHERE property_uid=?",
                        (new_uid, res.input_address, uid))
            for t in ("property_tags", "list_members", "search_items"):
                con.execute(f"UPDATE OR IGNORE {t} SET property_uid=? WHERE property_uid=?", (new_uid, uid))
                con.execute(f"DELETE FROM {t} WHERE property_uid=?", (uid,))
        uid = new_uid
    sets = ", ".join(f"{k} = ?" for k in snap)
    con.execute(f"UPDATE properties SET {sets}, last_lookup_at=? WHERE property_uid=?", [*snap.values(), ts, uid])
    _apply_coords_from_permits(con, uid, res.property)
    con.commit()
    return uid


def merge_into(con, old_uid: str, new_uid: str):
    """Move tags/lists/notes from old_uid onto existing new_uid, then delete old."""
    old = con.execute("SELECT * FROM properties WHERE property_uid=?", (old_uid,)).fetchone()
    new = con.execute("SELECT * FROM properties WHERE property_uid=?", (new_uid,)).fetchone()
    if old and new:
        notes = "\n".join(x for x in (new["notes"], old["notes"]) if x)
        status = new["canvass_status"] if new["canvass_status"] != "Not visited" else old["canvass_status"]
        con.execute("UPDATE properties SET notes=?, canvass_status=? WHERE property_uid=?", (notes, status, new_uid))
    for t in ("property_tags", "list_members"):
        con.execute(f"UPDATE OR IGNORE {t} SET property_uid=? WHERE property_uid=?", (new_uid, old_uid))
    con.execute("UPDATE search_items SET property_uid=? WHERE property_uid=?", (new_uid, old_uid))
    delete_properties(con, [old_uid], commit=False)


# --------------------------------------------------------------------------- queries / edits
def all_properties(con) -> list[dict]:
    rows = [dict(r) for r in con.execute("SELECT * FROM properties ORDER BY first_lookup_at, property_uid")]
    tags = {}
    for r in con.execute("SELECT property_uid, tag FROM property_tags ORDER BY tag"):
        tags.setdefault(r[0], []).append(r[1])
    lists = {}
    for r in con.execute("SELECT m.property_uid, l.name FROM list_members m JOIN lists l USING(list_id) ORDER BY l.name"):
        lists.setdefault(r[0], []).append(r[1])
    for r in rows:
        r["tags"] = tags.get(r["property_uid"], [])
        r["lists"] = lists.get(r["property_uid"], [])
        try:
            r["review_flags"] = json.loads(r.get("review_flags") or "[]")
        except ValueError:
            r["review_flags"] = []
    return rows


def get_property(con, uid: str) -> dict | None:
    r = con.execute("SELECT * FROM properties WHERE property_uid=?", (uid,)).fetchone()
    return dict(r) if r else None


def update_tracking(con, uid: str, *, canvass_status=None, notes=None, manual_solar=None,
                    manual_battery=None, tags=None):
    sets, vals = [], []
    if canvass_status is not None:
        if canvass_status not in C.CANVASS_STATUSES:
            raise ValueError(f"invalid canvass status {canvass_status!r}")
        sets.append("canvass_status=?"); vals.append(canvass_status)
    if notes is not None:
        sets.append("notes=?"); vals.append(notes)
    for col, v in (("manual_solar", manual_solar), ("manual_battery", manual_battery)):
        if v is not None:
            if v not in C.MANUAL_EQUIPMENT_VALUES:
                raise ValueError(v)
            sets.append(f"{col}=?"); vals.append(v)
            sets.append("manual_verified_at=?"); vals.append(now())
    if sets:
        con.execute(f"UPDATE properties SET {', '.join(sets)} WHERE property_uid=?", (*vals, uid))
    if tags is not None:
        con.execute("DELETE FROM property_tags WHERE property_uid=?", (uid,))
        con.executemany("INSERT OR IGNORE INTO property_tags VALUES (?,?)",
                        [(uid, t.strip()) for t in tags if t.strip()])
    con.commit()


def set_manual_coordinates(con, uid: str, lat: float, lon: float):
    if not (21.2 < lat < 21.8 and -158.4 < lon < -157.6):
        raise ValueError("Coordinates are outside Oahu")
    con.execute("UPDATE properties SET lat=?, lon=?, coord_source='Manually corrected by user', "
                "geocode_status=?, geocode_confidence='manual', geocoded_at=?, coord_manual=1 WHERE property_uid=?",
                (lat, lon, C.GEO_VERIFIED, now(), uid))
    con.commit()


def clear_manual_coordinates(con, uid: str):
    con.execute("UPDATE properties SET coord_manual=0, lat=NULL, lon=NULL, geocode_status=? WHERE property_uid=?",
                (C.GEO_PENDING, uid))
    con.commit()


def set_coordinates(con, uid: str, lat, lon, source: str, status: str, confidence: str, cache_key: str):
    con.execute("UPDATE properties SET lat=?, lon=?, coord_source=?, geocode_status=?, geocode_confidence=?, "
                "geocoded_at=? WHERE property_uid=? AND coord_manual=0",
                (lat, lon, source, status, confidence, now(), uid))
    con.execute("INSERT OR REPLACE INTO geocode_cache VALUES (?,?,?,?,?,?,?)",
                (cache_key, lat, lon, source, status, confidence, now()))
    con.commit()


def cached_geocode(con, key: str) -> dict | None:
    r = con.execute("SELECT * FROM geocode_cache WHERE address_key=?", (key,)).fetchone()
    return dict(r) if r else None


def delete_properties(con, uids: list[str], commit: bool = True) -> int:
    n = 0
    for uid in uids:
        con.execute("DELETE FROM property_tags WHERE property_uid=?", (uid,))
        con.execute("DELETE FROM list_members WHERE property_uid=?", (uid,))
        n += con.execute("DELETE FROM properties WHERE property_uid=?", (uid,)).rowcount
    if commit:
        con.commit()
    return n


def clear_all_properties(con) -> int:
    n = con.execute("SELECT COUNT(*) FROM properties").fetchone()[0]
    con.execute("DELETE FROM property_tags")
    con.execute("DELETE FROM list_members")
    con.execute("DELETE FROM properties")
    con.commit()
    return n


# --------------------------------------------------------------------------- lists
def lists(con) -> list[dict]:
    return [dict(r) for r in con.execute(
        "SELECT l.list_id, l.name, l.created_at, COUNT(m.property_uid) AS n FROM lists l "
        "LEFT JOIN list_members m USING(list_id) GROUP BY l.list_id ORDER BY l.name")]


def create_list(con, name: str) -> int:
    name = name.strip()
    if not name:
        raise ValueError("List name required")
    r = con.execute("SELECT list_id FROM lists WHERE name=?", (name,)).fetchone()
    if r:
        return r[0]
    cur = con.execute("INSERT INTO lists (name, created_at) VALUES (?,?)", (name, now()))
    con.commit()
    return cur.lastrowid


def rename_list(con, list_id: int, name: str):
    con.execute("UPDATE lists SET name=? WHERE list_id=?", (name.strip(), list_id))
    con.commit()


def delete_list(con, list_id: int, delete_properties_too: bool = False) -> int:
    removed = 0
    if delete_properties_too:
        uids = [r[0] for r in con.execute("SELECT property_uid FROM list_members WHERE list_id=?", (list_id,))]
        removed = delete_properties(con, uids, commit=False)
    con.execute("DELETE FROM list_members WHERE list_id=?", (list_id,))
    con.execute("DELETE FROM lists WHERE list_id=?", (list_id,))
    con.commit()
    return removed


def add_to_list(con, list_id: int, uids: list[str]):
    ts = now()
    con.executemany("INSERT OR IGNORE INTO list_members VALUES (?,?,?)", [(list_id, u, ts) for u in uids])
    con.commit()


def remove_from_list(con, list_id: int, uids: list[str]):
    con.executemany("DELETE FROM list_members WHERE list_id=? AND property_uid=?", [(list_id, u) for u in uids])
    con.commit()


def list_member_uids(con, list_id: int) -> list[str]:
    return [r[0] for r in con.execute("SELECT property_uid FROM list_members WHERE list_id=?", (list_id,))]


# --------------------------------------------------------------------------- search history
def searches(con) -> list[dict]:
    return [dict(r) for r in con.execute(
        "SELECT s.*, l.name AS list_name FROM searches s LEFT JOIN lists l USING(list_id) ORDER BY search_id DESC")]


def search_items(con, search_id: int) -> list[dict]:
    return [dict(r) for r in con.execute(
        "SELECT * FROM search_items WHERE search_id=? ORDER BY position", (search_id,))]


def delete_search(con, search_id: int):
    con.execute("DELETE FROM search_items WHERE search_id=?", (search_id,))
    con.execute("DELETE FROM searches WHERE search_id=?", (search_id,))
    con.commit()


# --------------------------------------------------------------------------- backup / restore
def backup(con, dest: Path | None = None) -> Path:
    C.BACKUP_DIR.mkdir(parents=True, exist_ok=True)
    dest = Path(dest or C.BACKUP_DIR / f"tracker-{datetime.now().strftime('%Y%m%d-%H%M%S')}.db")
    out = sqlite3.connect(dest)
    con.backup(out)
    out.close()
    return dest


def restore(backup_path: Path, target: Path | None = None) -> Path:
    """Validate a backup and replace tracker.db with it (current file is saved first)."""
    backup_path = Path(backup_path)
    target = Path(target or C.TRACKER_DB)
    test = sqlite3.connect(f"file:{backup_path}?mode=ro", uri=True)
    try:
        tables = {r[0] for r in test.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if not {"properties", "lists", "searches", "schema_version"} <= tables:
            raise ValueError("Not a tracker.db backup")
    finally:
        test.close()
    if target.exists():
        C.BACKUP_DIR.mkdir(parents=True, exist_ok=True)
        shutil.copy2(target, C.BACKUP_DIR / f"tracker-before-restore-{datetime.now().strftime('%Y%m%d-%H%M%S')}.db")
    for suffix in ("-wal", "-shm"):
        side = Path(str(target) + suffix)
        if side.exists():
            side.unlink()
    shutil.copy2(backup_path, target)
    return target
