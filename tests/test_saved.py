"""Quick Check answers from saved data when the City's site can't be read."""
import sqlite3

import pytest

from oahu_solar import dpp
from oahu_solar import portal as P
from oahu_solar.ui import brand as Bd
from oahu_solar.ui import common as U
from oahu_solar.ui import saved


def _portal(tmk, house, desc="PW - Install Tesla Powerwall battery", permit="BP-2026-1"):
    return {"permit": permit, "tmks": [tmk], "house": house, "address": "", "type": "Quick Permit", "status": "Issued",
            "desc": f"[TMK: {tmk}] {house} A ST // Jane Doe - {desc}", "created": "2026-03-02", "issued": "2026-03-04"}


@pytest.fixture
def home(fixture_db, monkeypatch):
    """A solar home with no battery in the open data, alone on its lot."""
    con = sqlite3.connect(fixture_db, check_same_thread=False)
    con.row_factory = sqlite3.Row
    monkeypatch.setattr(U, "permits_con", lambda: con)
    monkeypatch.setattr(Bd, "_portal_version", lambda: 1.0)
    prop = dict(con.execute("""SELECT pr.* FROM properties pr JOIN property_permits pp USING (property_key)
        JOIN permits p USING (objectid) JOIN permit_class k USING (objectid)
        WHERE k.pv_install = 1 AND k.battery_install = 0 AND pp.shared_link = 0 AND pr.unit = ''
          AND pr.n_battery_permits = 0 AND pr.battery_status = 'Not found'
          AND p.status_category = 'Completed (permit closed)' LIMIT 1""").fetchone())
    prop["geo_tmk"] = "99999999"
    return prop


def _with(monkeypatch, *permits):
    monkeypatch.setattr(saved, "_index", lambda v: P.index({"permits": list(permits)}))


def test_battery_permit_from_the_new_city_site(home, monkeypatch):
    _with(monkeypatch, _portal("99999999", P._house(home["house"])))
    c = saved.saved_card(home)
    assert c["emoji"] == "🔋" and "2026" in c["verdict"]
    assert "Powerwall" in c["lines"] and "Jane" not in c["full"] and not c["permit_name"]


def test_no_battery_is_worded_as_saved_data(home, monkeypatch):
    _with(monkeypatch, _portal("88888888", "1"))
    c = saved.saved_card(home)
    assert c["emoji"] == "☀️" and "saved data" in c["verdict"] and c["has_solar"]


def test_unsettled_lot_is_not_called_battery_free(home, monkeypatch):
    _with(monkeypatch, _portal("99999999", ""))
    monkeypatch.setitem(home, "unit", "A")
    assert saved.saved_card(home)["emoji"] == "❔"


def test_missing_battery_data_is_not_called_battery_free(home, monkeypatch):
    monkeypatch.setattr(saved, "_index", lambda v: {})
    assert saved.saved_card(home)["emoji"] == "❔"


@pytest.fixture
def dead_site(monkeypatch):
    import socket
    calls = []

    def refuse(*a, **k):
        calls.append(a)
        raise TimeoutError("timed out")
    monkeypatch.setattr(socket, "getaddrinfo", lambda *a, **k: [(0, 0, 0, "", ("192.0.2.1", 443))])
    monkeypatch.setattr(socket, "create_connection", refuse)
    monkeypatch.setattr(dpp, "_state", (False, 0.0))
    return calls


def test_dead_site_is_probed_once_for_every_kind_of_request(dead_site):
    from concurrent.futures import ThreadPoolExecutor
    asks = [lambda: dpp.fetch_lot("87020045"), lambda: dpp.fetch_owners(dpp._object_url("1")),
            lambda: dpp.find_tmk_by_address("87-890", "HAKEAKEA ST"), lambda: dpp.fetch_permits_by_tmk("87020045")]
    with ThreadPoolExecutor(4) as pool:
        for f in [pool.submit(a) for a in asks * 3]:
            with pytest.raises(dpp.DPPDown):
                f.result()
    assert len(dead_site) == 1


def test_area_check_keeps_saved_colours_when_the_site_is_down(dead_site, monkeypatch):
    import pandas as pd
    import streamlit as st
    state = {"sr_auto": {"area": "a", "left": 50}}
    monkeypatch.setattr(st, "session_state", state)
    Bd._check(pd.DataFrame([dict(property_key="k", tmk="87020045")]))
    assert state["sr_checked"] == {} and state["sr_auto"] is None and state["sr_auto_err"]


def test_permits_button_opens_the_new_site_without_a_dpp_page():
    from oahu_solar.ui import quick as Q
    assert "honolulu.my.site.com/s/global-search/87020045" in Q._permits_button("", "87020045", "")
    assert "dppweb" in Q._permits_button(dpp._object_url("1"), "87020045", "")
    assert Q._permits_button("", "", "") == ""
