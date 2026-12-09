"""Saved City (DPP) lookups, so an area checked once doesn't need checking again.

One row per lot (TMK): the City permit list, the City page link, the current owners and when it was read.
Kept in data/checks.db (its own file: rebuilding the permit database never touches it). If a Supabase project is
set up (SUPABASE_URL + SUPABASE_KEY), rows are also copied to its `dpp_lookups` table, so the phone and the laptop
share them; without one, everything stays on this machine. A failure to reach Supabase never breaks a check.
"""
from __future__ import annotations

import json
import logging
import sqlite3
import threading
import time
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone

from . import config as C

log = logging.getLogger(__name__)
_lock = threading.Lock()
_con: sqlite3.Connection | None = None
_remote: dict | None = None  # {"url", "key"} or None
_last_pull = 0.0
PULL_EVERY = 30  # seconds between looks for rows another device added
TABLE = "dpp_lookups"


def configure(remote: dict | None) -> None:
    global _remote
    _remote = remote


def _db() -> sqlite3.Connection:
    global _con
    if _con is None:
        C.DATA_DIR.mkdir(parents=True, exist_ok=True)
        _con = sqlite3.connect(C.DATA_DIR / "checks.db", check_same_thread=False)
        _con.execute("CREATE TABLE IF NOT EXISTS lookups (tmk TEXT PRIMARY KEY, permits TEXT NOT NULL, url TEXT, "
                     "owners TEXT, checked_at TEXT NOT NULL)")
        _con.execute("CREATE INDEX IF NOT EXISTS lookups_url ON lookups(url)")
        _con.execute("CREATE TABLE IF NOT EXISTS meta (k TEXT PRIMARY KEY, v TEXT)")
        _con.commit()
    return _con


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _api(method: str, query: str, body=None, prefer: str = "") -> list | None:
    req = urllib.request.Request(f"{_remote['url']}/rest/v1/{TABLE}{query}", method=method,
                                 data=None if body is None else json.dumps(body).encode())
    req.add_header("apikey", _remote["key"])
    req.add_header("Authorization", f"Bearer {_remote['key']}")
    req.add_header("Content-Type", "application/json")
    if prefer:
        req.add_header("Prefer", prefer)
    with urllib.request.urlopen(req, timeout=15) as r:
        raw = r.read()
    return json.loads(raw) if raw else None


def _store(rows: list[tuple]) -> None:
    with _lock:
        _db().executemany("INSERT OR REPLACE INTO lookups VALUES (?,?,?,?,?)", rows)
        _db().commit()


def pull(force: bool = False) -> None:
    """Copy rows other devices saved since the last look (at most every PULL_EVERY seconds)."""
    global _last_pull
    if not _remote or (not force and time.time() - _last_pull < PULL_EVERY):
        return
    _last_pull = time.time()
    with _lock:
        row = _db().execute("SELECT v FROM meta WHERE k='pulled'").fetchone()
    since = row[0] if row else ""
    newest = since
    try:
        while True:  # Supabase hands out 1000 rows at a time
            q = "?select=tmk,permits,url,owners,checked_at&order=checked_at.asc&limit=1000"
            if newest:  # a little overlap, in case a device's clock or write lagged
                back = (datetime.fromisoformat(newest) - timedelta(minutes=2)).isoformat()
                q += "&checked_at=gte." + urllib.parse.quote(back)
            got = _api("GET", q) or []
            _store([(g["tmk"], json.dumps(g["permits"]), g.get("url"), None if g.get("owners") is None else json.dumps(g["owners"]),
                     g["checked_at"]) for g in got])
            top = got[-1]["checked_at"] if got else newest
            if len(got) < 1000 or top == newest:
                break
            newest = top
        if got:
            newest = got[-1]["checked_at"]
        with _lock:
            _db().execute("INSERT OR REPLACE INTO meta VALUES ('pulled', ?)", (newest,))
            _db().commit()
    except Exception as e:
        log.warning("Couldn't read saved checks from Supabase: %s", e)


def get_many(tmks) -> dict[str, dict]:
    """{tmk: {"permits": [...], "url": str, "owners": [(name, addr)], "checked_at": iso}} for the lots saved."""
    pull()
    tmks = [t for t in dict.fromkeys(tmks) if t]
    out = {}
    with _lock:
        for i in range(0, len(tmks), 500):
            part = tmks[i:i + 500]
            q = f"SELECT tmk, permits, url, owners, checked_at FROM lookups WHERE tmk IN ({','.join('?' * len(part))})"
            for tmk, p, url, o, at in _db().execute(q, part):
                out[tmk] = {"permits": json.loads(p), "url": url,
                            "owners": [tuple(x) for x in json.loads(o or "[]")], "checked_at": at}
    return out


def owners(url: str) -> list[tuple[str, str]] | None:
    """Saved current owners for a City page link, or None if that page was never read."""
    if not url:
        return None
    with _lock:
        row = _db().execute("SELECT owners FROM lookups WHERE url = ? AND owners IS NOT NULL "
                            "ORDER BY checked_at DESC LIMIT 1", (url,)).fetchone()
    return [tuple(x) for x in json.loads(row[0])] if row else None


def put(tmk: str, permits: list[dict], url: str, owners_: list[tuple[str, str]] | None) -> None:
    put_many([(tmk, permits, url, owners_)])


def put_many(items: list[tuple[str, list[dict], str, list[tuple[str, str]] | None]]) -> None:
    """Save lookups [(tmk, permits, url, owners)]: here at once, and to Supabase in one request."""
    if not items:
        return
    at = _now()
    _store([(t, json.dumps(p), u, None if o is None else json.dumps(o), at) for t, p, u, o in items])
    if _remote:
        try:
            _api("POST", "?on_conflict=tmk", [{"tmk": t, "permits": p, "url": u, "owners": None if o is None else [list(x) for x in o],
                                               "checked_at": at} for t, p, u, o in items],
                 prefer="resolution=merge-duplicates,return=minimal")
        except Exception as e:
            log.warning("Couldn't save checks to Supabase: %s", e)
