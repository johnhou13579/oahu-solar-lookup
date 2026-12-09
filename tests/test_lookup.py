"""Address matching against a permits.db built from real permit records (tests/fixtures)."""
from oahu_solar import config as C


def one(matcher, text):
    return matcher.match_one(text)


def test_exact_match(matcher):
    r = one(matcher, "44-10 NOHOKAI PL")
    assert r.match_confidence == C.MATCH_EXACT
    assert r.property["classification"] == C.CLS_SOLAR_NO_BATTERY


def test_suffix_abbreviation_and_case(matcher):
    r = one(matcher, "44-10 Nohokai Place")
    assert r.match_confidence == C.MATCH_NORMALIZED
    assert r.property["property_key"] == "44-10|NOHOKAI PL|"


def test_full_mailing_address(matcher):
    r = one(matcher, "44-10 Nohokai Pl, Kaneohe, HI 96744")
    assert r.property and r.property["property_key"] == "44-10|NOHOKAI PL|"


def test_missing_suffix(matcher):
    r = one(matcher, "91-1103 Hualewa")
    assert r.match_confidence == C.MATCH_NORMALIZED and r.property["property_key"] == "91-1103|HUALEWA PL|"


def test_hyphenated_house_numbers_never_merged(matcher):
    assert one(matcher, "911103 Hualewa Pl").property is None


def test_leading_zero_variant(matcher):
    r = one(matcher, "41-037 Kaulu Street")
    assert r.property and r.property["property_key"] == "41-37|KAULU ST|"


def test_typo_is_possible_match_only(matcher):
    r = one(matcher, "44-10 Nohokia Pl")       # transposed letters
    assert r.match_confidence in (C.MATCH_POSSIBLE, C.MATCH_AMBIGUOUS)
    assert r.property is None                  # never auto-assigned
    assert any(c["property_key"] == "44-10|NOHOKAI PL|" for c in r.candidates)


def test_different_house_number_never_assigned(matcher):
    r = one(matcher, "44-12 Nohokai Pl")
    assert r.property is None and not r.candidates
    assert r.match_confidence == C.MATCH_NOT_FOUND


def test_nonexistent_address(matcher):
    r = one(matcher, "99-999 Nowhere St")
    assert r.match_confidence == C.MATCH_NOT_FOUND and r.property is None


def test_unit_numbers_are_separate_properties(matcher):
    a = one(matcher, "91-1641 Honouliuli St #33")
    b = one(matcher, "91-1641 HONOULIULI ST UNIT 33 EWA BEACH 96706")
    assert a.property and a.property["property_key"] == b.property["property_key"] == "91-1641|HONOULIULI ST|33"
    c = one(matcher, "91-1641 Honouliuli St Unit 34")
    assert c.property is None or c.property["property_key"] != a.property["property_key"]


def test_ambiguous_units_without_unit_number(matcher):
    r = one(matcher, "1001 Wilder Ave")
    if r.property is None:   # no building-level record -> user must choose a unit
        assert r.match_confidence == C.MATCH_AMBIGUOUS and len(r.candidates) > 1
    else:                    # building-level record exists; units noted separately
        assert "unit" in r.match_note


def test_unit_without_record_suggests_building(matcher):
    r = one(matcher, "44-10 Nohokai Pl Unit B")
    assert r.match_confidence == C.MATCH_POSSIBLE and r.property is None
    assert r.candidates[0]["property_key"] == "44-10|NOHOKAI PL|"


def test_duplicates_in_bulk(matcher):
    res = matcher.match_many(["44-10 NOHOKAI PL", "3956 Sierra Dr", "44-10 Nohokai Place, Kaneohe HI 96744"])
    assert res[2].duplicate_of == 0
    assert res[2].property["property_key"] == res[0].property["property_key"]
    assert [r.position for r in res] == [0, 1, 2]   # submitted order preserved


def test_multiple_permits_same_property(matcher):
    r = one(matcher, "1601 Punahou St")
    permits = matcher.permits_for(r.property["property_key"])
    assert len(permits) > 50
    assert r.property["classification"] == C.CLS_SOLAR_AND_BATTERY


def test_tmk_search(matcher):
    pk = one(matcher, "3956 Sierra Dr").property
    tmk = pk["tmks"].split(",")[0]
    r = one(matcher, f"TMK {tmk[0]}-{tmk[1]}-{tmk[2:5]}:{tmk[5:]}")
    assert r.property or r.candidates


def test_categories_from_real_records(matcher):
    expect = {
        "563-A 22nd Ave": C.CLS_SOLAR_AND_BATTERY,
        # DPP shows "Installing new PV system (40) modules with battery storage"; the open data has the
        # battery text but marks the PV only via solar=Y + electrical work
        "92-1040 Luawainui St": C.CLS_SOLAR_AND_BATTERY,
        "95-221 Kipapa Dr": C.CLS_UNCERTAIN,          # PV removal on record
        "99-54-A Nalopaka Pl": C.CLS_SOLAR_NO_BATTERY,  # 2023 cancelled, 2024 completed (A2024-10-0532)
        "99-54 Nalopaka Pl": C.CLS_SOLAR_NO_BATTERY,  # 2024 online PV permits (blank text in open data)
        "728 Ala Moana": C.CLS_UNCERTAIN,             # issued, not finalized
        "41-1358 Kuhimana St": C.CLS_SOLAR_NO_BATTERY,  # "PV SYSTEM (NO BATTERY)"
        "3536 Harding Ave": C.CLS_NONE,               # telecom battery cabinet removal only
        "1440 Kapiolani Blvd": C.CLS_NONE,
        "3956 Sierra Dr": C.CLS_SOLAR_NO_BATTERY,
    }
    for addr, cls in expect.items():
        r = one(matcher, addr)
        assert r.property, addr
        assert r.property["classification"] == cls, (addr, r.property["classification"], r.property["review_flags"])


def test_battery_absence_wording(matcher):
    r = one(matcher, "3956 Sierra Dr")
    assert r.property["battery_status"] == "Not found"   # never "No battery"


def test_permit_details_have_evidence(matcher):
    r = one(matcher, "563-A 22nd Ave")
    ps = matcher.permits_for(r.property["property_key"])
    bat = [p for p in ps if p["battery_install"]]
    assert bat and all(p["reason"] and p["rules"] and p["permit_no"] is not None for p in bat)


def test_neighbouring_cancelled_permit_is_flagged_not_counted(matcher):
    r = one(matcher, "99-54 Nalopaka Pl")
    assert r.property["solar_status"] == "Recorded"     # its own 2024 permits, not 99-54-A's cancelled one
    assert any("another address on the same parcel" in f for f in r.property["review_flags"])
