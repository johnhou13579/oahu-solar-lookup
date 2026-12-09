from oahu_solar import checks as K


def test_saved_lookups_round_trip(tmp_path, monkeypatch):
    monkeypatch.setattr(K.C, "DATA_DIR", tmp_path)
    monkeypatch.setattr(K, "_con", None)
    K.configure(None)
    assert K.get_many(["12345678"]) == {}
    assert K.owners("https://x/page") is None
    K.put("12345678", [{"application_no": "A1"}], "https://x/page", [("Jane Doe", "1 X St")])
    got = K.get_many(["12345678", "99999999", ""])
    assert list(got) == ["12345678"]
    assert got["12345678"]["permits"] == [{"application_no": "A1"}]
    assert K.owners("https://x/page") == [("Jane Doe", "1 X St")]
    K.put("12345678", [], "https://x/page", [])  # a re-check replaces the old copy
    assert K.get_many(["12345678"])["12345678"]["permits"] == []
    assert (tmp_path / "checks.db").exists()
