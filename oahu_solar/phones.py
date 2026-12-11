"""📞 Find phone: the homeowner's phone numbers from BatchData's skip trace (about 7¢ a home), for homes marked
🚪 Not home. Only numbers that are still connected and not on the Do Not Call list are shown to call.

Results are kept (Supabase saved_homes row, data.phones; else data/phones.json) so a home is never paid for twice.
The key is BATCHDATA_API_KEY, from the environment, Streamlit secrets or the project's .env file.
"""
from __future__ import annotations

import json
import os
import re
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LOCAL = ROOT / "data" / "phones.json"
URL = "https://api.batchdata.com/api/v1/property/skip-trace"


def api_key() -> str:
    v = os.environ.get("BATCHDATA_API_KEY", "")
    if not v:
        try:
            import streamlit as st
            v = str(st.secrets.get("BATCHDATA_API_KEY", ""))
        except Exception:
            v = ""
    if not v and (ROOT / ".env").exists():
        for line in (ROOT / ".env").read_text().splitlines():
            if line.startswith("BATCHDATA_API_KEY="):
                v = line.split("=", 1)[1]
    return v.strip().strip("'\"")


def _street(addr: str) -> str:
    return re.sub(r"\bKAM HWY\b", "KAMEHAMEHA HWY", addr.upper()).title()


def summarize(person: dict) -> dict:
    """One skip-trace result -> what the card shows: the name, callable numbers (connected, not Do Not Call),
    and how many others were left out."""
    nums = person.get("phoneNumbers") or []
    ok = [{"n": p["number"], "type": "cell" if p.get("type") == "Mobile" else "home",
           "last": str(p.get("lastReportedDate") or "")[:10]}
          for p in nums if p.get("reachable") and not p.get("dnc")]
    flags = [w for w, on in (("deceased", (person.get("death") or {}).get("deceased")),
                             ("litigator", person.get("litigator"))) if on]
    if "litigator" in flags:  # a known TCPA litigator: never call
        ok = []
    return {"at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "name": (person.get("name") or {}).get("full", ""),
            "owner": (((person.get("property") or {}).get("owner") or {}).get("name") or {}).get("full", ""),
            "ok": ok, "left_out": len(nums) - len(ok), "flags": flags}


def lookup(addr: str, city: str, zip_: str, state: str = "HI") -> dict:
    """Skip-trace one address. Raises RuntimeError with a message fit to show."""
    key = api_key()
    if not key:
        raise RuntimeError("No BatchData key set up (BATCHDATA_API_KEY).")
    body = {"requests": [{"propertyAddress": {"street": _street(addr), "city": city.title(), "state": state,
                                              "zip": zip_}}]}
    req = urllib.request.Request(URL, data=json.dumps(body).encode(), headers={
        "Authorization": f"Bearer {key}", "Content-Type": "application/json", "Accept": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            out = json.loads(r.read())
    except urllib.error.HTTPError as e:
        try:
            msg = json.loads(e.read())["status"]["message"]
        except Exception:
            msg = f"error {e.code}"
        raise RuntimeError(f"BatchData said: {msg}") from None
    except Exception:
        raise RuntimeError("Couldn't reach BatchData. Check the connection and try again.") from None
    persons = (out.get("results") or {}).get("persons") or []
    if not persons or not (persons[0].get("meta") or {}).get("matched"):
        return {"at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "name": "", "owner": "",
                "ok": [], "left_out": 0, "flags": [], "nomatch": True}
    return summarize(persons[0])


# --- keeping results -------------------------------------------------------------------------------------
def _api(sync: dict, q: str, method: str = "GET", body=None, prefer: str = ""):
    req = urllib.request.Request(sync["url"] + "/rest/v1/saved_homes" + q, method=method,
                                 data=json.dumps(body).encode() if body is not None else None,
                                 headers={"apikey": sync["key"], "Authorization": "Bearer " + sync["key"],
                                          "Content-Type": "application/json", **({"Prefer": prefer} if prefer else {})})
    with urllib.request.urlopen(req, timeout=20) as r:
        return json.loads(r.read() or b"null") if method == "GET" else None


def load_all(sync: dict | None) -> dict[str, dict]:
    """{home key: phones} for every home looked up so far."""
    if sync:
        rows = _api(sync, "?select=key,phones:data->phones&data->phones=not.is.null")
        return {r["key"]: r["phones"] for r in rows}
    try:
        return json.loads(LOCAL.read_text())
    except Exception:
        return {}


def save(sync: dict | None, key: str, phones: dict, home: dict) -> None:
    """Keep one home's result, next to its door-knock marks and notes (the rest of its row is left as it is)."""
    if sync:
        rows = _api(sync, f"?select=data,status&key=eq.{urllib.parse.quote(key, safe='')}")
        data, status = (rows[0]["data"], rows[0]["status"]) if rows else (home, "kept")
        _api(sync, "?on_conflict=key", "POST", [{"key": key, "data": {**data, "phones": phones}, "status": status}],
             "resolution=merge-duplicates,return=minimal")
        return
    allp = load_all(None)
    allp[key] = phones
    LOCAL.parent.mkdir(parents=True, exist_ok=True)
    LOCAL.write_text(json.dumps(allp))
