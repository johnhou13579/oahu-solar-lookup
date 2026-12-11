from oahu_solar import phones as PH


def _person(**kw):
    p = {"name": {"full": "Pat Example"},
         "property": {"owner": {"name": {"full": "Pat Q Example"}}},
         "death": {"deceased": False}, "litigator": False,
         "phoneNumbers": [
             {"number": "8085550101", "type": "Mobile", "reachable": True, "dnc": False, "lastReportedDate": "2026-01-01T00:00:00.000Z"},
             {"number": "8085550102", "type": "Land Line", "reachable": True, "dnc": False, "lastReportedDate": "2024-12-15T00:00:00.000Z"},
             {"number": "8085550103", "type": "Mobile", "reachable": False, "dnc": False},   # disconnected
             {"number": "8085550104", "type": "Mobile", "reachable": True, "dnc": True},     # Do Not Call
         ]}
    p.update(kw)
    return p


def test_only_connected_numbers_not_on_do_not_call():
    s = PH.summarize(_person())
    assert [(x["n"], x["type"], x["last"]) for x in s["ok"]] == [("8085550101", "cell", "2026-01-01"),
                                                                  ("8085550102", "home", "2024-12-15")]
    assert s["left_out"] == 2
    assert (s["name"], s["owner"], s["flags"]) == ("Pat Example", "Pat Q Example", [])


def test_litigator_gets_no_numbers():
    s = PH.summarize(_person(litigator=True))
    assert s["ok"] == [] and s["left_out"] == 4 and s["flags"] == ["litigator"]


def test_kam_hwy_spelled_out():
    assert PH._street("53-676 KAM HWY") == "53-676 Kamehameha Hwy"
