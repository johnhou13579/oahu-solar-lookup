from streamlit.testing.v1 import AppTest


def _app():
    from oahu_solar.ui import brand as Bd
    Bd._sync = lambda: {"url": "https://example.invalid", "key": "k"}
    home = {"lat": 21.3, "lon": -158.0, "meta": "", "go": "", "city": ""}
    rows = [
        {"key": "a", "status": "nothome", "data": {**home, "addr": "1 A ST", "visits": [{"at": "2026-12-08T20:00:00Z", "o": "nothome"}]}},
        {"key": "b", "status": "done", "data": {**home, "addr": "2 B ST", "visits": [
            {"at": "2026-12-08T21:00:00Z", "o": "nothome"}, {"at": "2026-12-10T01:00:00Z", "o": "done"}]}},
        {"key": "arc:c", "status": "noint", "data": {**home, "addr": "3 C", "visits": [{"at": "2026-12-09T01:00:00Z", "o": "noint"}]}},
    ]
    Bd._visit_rows = lambda sync: rows
    Bd._visits_view()


def test_visits_by_hawaii_day_and_come_back_list():
    at = AppTest.from_function(_app).run(timeout=30)
    assert not at.exception
    assert at.selectbox[0].options == ["🚪 Come back — not home last time (1)",
                                       "Wed Dec 9 — 1 door (1 knocked)",      # 01:00 UTC Dec 10 = Dec 9 in Hawaii
                                       "Tue Dec 8 — 2 doors (2 not home)"]    # Arcadia's visit isn't in the Oahu list


def _arc_app():
    from oahu_solar.ui import brand as Bd
    Bd._sync = lambda: {"url": "https://example.invalid", "key": "k"}
    home = {"lat": 34.1, "lon": -118.0, "meta": "", "go": "", "city": ""}
    rows = [
        {"key": "a", "status": "done", "data": {**home, "addr": "1 A ST", "visits": [{"at": "2026-12-08T20:00:00Z", "o": "done"}]}},
        {"key": "arc:c", "status": "nothome", "data": {**home, "addr": "3 C", "visits": [{"at": "2026-12-09T07:30:00Z", "o": "nothome"}]}},
    ]
    Bd._visit_rows = lambda sync: rows
    Bd._visits_view(arcadia=True)


def test_arcadia_visits_in_california_time():
    at = AppTest.from_function(_arc_app).run(timeout=30)
    assert not at.exception
    assert at.selectbox[0].options == ["🚪 Come back — not home last time (1)",
                                       "Tue Dec 8 — 1 door (1 not home)"]   # 07:30 UTC Dec 9 = Dec 8 in Arcadia
