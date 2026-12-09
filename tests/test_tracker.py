"""tracker.db persistence, de-duplication, lists, refresh safety."""
import shutil
import sqlite3

import pytest

from oahu_solar import config as C
from oahu_solar import permits_db
from oahu_solar import tracker as T
from oahu_solar.ingest import build_database
from oahu_solar.lookup import LookupResult, Matcher

COV = "test coverage"


def search(tracker, matcher, addrs, list_id=None):
    res = matcher.match_many(addrs)
    T.save_lookup(tracker, res, "\n".join(addrs), COV, list_id=list_id)
    return res


def n_props(con):
    return con.execute("SELECT COUNT(*) FROM properties").fetchone()[0]


def test_persists_after_restart(tmp_path, matcher):
    db = tmp_path / "t.db"
    con = T.connect(db)
    search(con, matcher, ["44-10 Nohokai Pl", "99-999 Nowhere St"])
    con.close()
    con2 = T.connect(db)
    assert n_props(con2) == 2
    assert {r["classification"] for r in T.all_properties(con2)} == {C.CLS_SOLAR_NO_BATTERY, C.CLS_NOT_FOUND}


def test_same_address_twice_no_duplicate(tracker, matcher):
    search(tracker, matcher, ["44-10 Nohokai Pl"])
    search(tracker, matcher, ["44-10 Nohokai Pl"])
    assert n_props(tracker) == 1
    assert len(T.searches(tracker)) == 2


def test_equivalent_variations_no_duplicate(tracker, matcher):
    search(tracker, matcher, ["44-10 NOHOKAI PL", "44-10 Nohokai Place, Kaneohe, HI 96744", "44-10 nohokai pl."])
    assert n_props(tracker) == 1


def test_tracking_data_survives_new_lookup(tracker, matcher):
    search(tracker, matcher, ["44-10 Nohokai Pl"])
    uid = T.all_properties(tracker)[0]["property_uid"]
    T.update_tracking(tracker, uid, canvass_status="Interested", notes="bill collected next week",
                      tags=["older solar", "kaneohe"], manual_battery="Confirmed present")
    first = T.get_property(tracker, uid)["first_lookup_at"]
    search(tracker, matcher, ["44-10 Nohokai Place"])
    p = T.all_properties(tracker)[0]
    assert p["canvass_status"] == "Interested" and p["notes"] == "bill collected next week"
    assert sorted(p["tags"]) == ["kaneohe", "older solar"]
    assert p["manual_battery"] == "Confirmed present"        # manual info not overwritten
    assert p["battery_status"] == "Not found"                 # permit finding kept separately
    assert p["first_lookup_at"] == first and p["last_lookup_at"] >= first


def test_delete_property_keeps_permits(tracker, matcher, fixture_db):
    search(tracker, matcher, ["44-10 Nohokai Pl"])
    before = sqlite3.connect(fixture_db).execute("SELECT COUNT(*) FROM permits").fetchone()[0]
    T.delete_properties(tracker, [T.all_properties(tracker)[0]["property_uid"]])
    assert n_props(tracker) == 0
    assert sqlite3.connect(fixture_db).execute("SELECT COUNT(*) FROM permits").fetchone()[0] == before
    search(tracker, matcher, ["44-10 Nohokai Pl"])           # can be re-added
    assert n_props(tracker) == 1


def test_lists_multi_membership_and_delete_list_keeps_properties(tracker, matcher):
    a = T.create_list(tracker, "Kaneohe")
    b = T.create_list(tracker, "Older Solar Systems")
    search(tracker, matcher, ["44-10 Nohokai Pl"], list_id=a)
    uid = T.all_properties(tracker)[0]["property_uid"]
    T.add_to_list(tracker, b, [uid])
    assert sorted(T.all_properties(tracker)[0]["lists"]) == ["Kaneohe", "Older Solar Systems"]
    assert n_props(tracker) == 1
    T.rename_list(tracker, a, "Kaneohe Bay")
    T.delete_list(tracker, b)
    assert n_props(tracker) == 1 and T.all_properties(tracker)[0]["lists"] == ["Kaneohe Bay"]
    T.delete_list(tracker, a, delete_properties_too=True)
    assert n_props(tracker) == 0


def test_unmatched_corrected_and_rechecked(tracker, matcher):
    search(tracker, matcher, ["44-10 Nohokia Pl"])          # typo -> possible match, not saved as matched
    p = T.all_properties(tracker)[0]
    assert p["property_uid"].startswith("unmatched:")
    T.update_tracking(tracker, p["property_uid"], notes="typo from flyer list")
    new_uid = T.refresh_property(tracker, p["property_uid"], matcher.match_one("44-10 Nohokai Pl"), COV)
    q = T.get_property(tracker, new_uid)
    assert new_uid == "oahu:44-10|NOHOKAI PL|" and q["notes"] == "typo from flyer list"
    assert q["classification"] == C.CLS_SOLAR_NO_BATTERY and n_props(tracker) == 1


def test_corrected_address_merges_into_existing(tracker, matcher):
    search(tracker, matcher, ["44-10 Nohokai Pl", "44-10 Nohokia Pl"])
    bad = [p for p in T.all_properties(tracker) if p["property_uid"].startswith("unmatched:")][0]
    T.update_tracking(tracker, bad["property_uid"], notes="from typo row")
    T.refresh_property(tracker, bad["property_uid"], matcher.match_one("44-10 Nohokai Pl"), COV)
    assert n_props(tracker) == 1 and "from typo row" in T.all_properties(tracker)[0]["notes"]


def test_search_history_delete_keeps_properties(tracker, matcher):
    search(tracker, matcher, ["44-10 Nohokai Pl", "3956 Sierra Dr", "44-10 Nohokai Pl"])
    s = T.searches(tracker)[0]
    assert s["total"] == 3 and s["new_properties"] == 2
    items = T.search_items(tracker, s["search_id"])
    assert items[2]["duplicate_of"] == 0
    T.delete_search(tracker, s["search_id"])
    assert T.searches(tracker) == [] and n_props(tracker) == 2


def test_permit_refresh_preserves_tracker(tmp_path, fixture_db):
    """Rebuild permits.db from scratch; tracker notes/status/coords and stable ids survive."""
    m1 = Matcher(permits_db.connect(fixture_db))
    con = T.connect(tmp_path / "t.db")
    search(con, m1, ["563-A 22nd Ave"])
    uid = T.all_properties(con)[0]["property_uid"]
    T.update_tracking(con, uid, canvass_status="Appointment scheduled", notes="Tue 10am")
    T.set_manual_coordinates(con, uid, 21.2801, -157.8102)
    rebuilt = tmp_path / "permits_rebuilt.db"
    orig = C.PARCEL_CSV
    C.PARCEL_CSV = tmp_path / "none.csv"
    try:
        from tests.conftest import FIXTURE
        build_database(FIXTURE, rebuilt, log=lambda *a: None)
    finally:
        C.PARCEL_CSV = orig
    m2 = Matcher(permits_db.connect(rebuilt))
    search(con, m2, ["563-A 22nd Avenue"])
    p = T.all_properties(con)
    assert len(p) == 1 and p[0]["property_uid"] == uid
    assert p[0]["canvass_status"] == "Appointment scheduled" and p[0]["notes"] == "Tue 10am"
    assert (p[0]["lat"], p[0]["lon"], p[0]["coord_manual"]) == (21.2801, -157.8102, 1)


def test_coordinates_persist_and_no_geocoding_network(monkeypatch, tmp_path, matcher):
    import urllib.request

    def boom(*a, **k):
        raise AssertionError("network call during search")
    monkeypatch.setattr(urllib.request, "urlopen", boom)
    db = tmp_path / "t.db"
    con = T.connect(db)
    res = matcher.match_many(["3956 Sierra Dr"])
    res[0].property.update(lat=21.28, lon=-157.79, geo_status=C.GEO_VERIFIED, geo_source="test parcel",
                           geo_confidence="high", geo_tmk="32034001")
    T.save_lookup(con, res, "x", COV)
    con.close()
    p = T.all_properties(T.connect(db))[0]
    assert (p["lat"], p["lon"], p["geocode_status"]) == (21.28, -157.79, C.GEO_VERIFIED)
    assert T.cached_geocode(T.connect(db), "3956|SIERRA DR|")["lat"] == 21.28


def test_manual_coordinates_validation(tracker, matcher):
    search(tracker, matcher, ["3956 Sierra Dr"])
    uid = T.all_properties(tracker)[0]["property_uid"]
    with pytest.raises(ValueError):
        T.set_manual_coordinates(tracker, uid, 40.0, -74.0)   # not Oahu


def test_backup_and_restore(tmp_path, matcher, monkeypatch):
    monkeypatch.setattr(C, "BACKUP_DIR", tmp_path / "bk")
    db = tmp_path / "t.db"
    con = T.connect(db)
    search(con, matcher, ["44-10 Nohokai Pl"])
    b = T.backup(con)
    T.clear_all_properties(con)
    con.close()
    T.restore(b, db)
    assert n_props(T.connect(db)) == 1


def test_invalid_status_rejected(tracker, matcher):
    search(tracker, matcher, ["44-10 Nohokai Pl"])
    uid = T.all_properties(tracker)[0]["property_uid"]
    with pytest.raises(ValueError):
        T.update_tracking(tracker, uid, canvass_status="Maybe")


def test_migrations_idempotent(tmp_path):
    db = tmp_path / "t.db"
    T.connect(db).close()
    con = T.connect(db)
    assert T.migrate(con) == len(T.MIGRATIONS)
