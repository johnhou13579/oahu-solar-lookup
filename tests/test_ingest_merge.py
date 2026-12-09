from collections import Counter, defaultdict

from oahu_solar.ingest import _merge_missing_suffix


def _setup(keys):
    links = defaultdict(list)
    for i, k in enumerate(keys):
        links[k].append((i, "joblocation", "consistent", False))
    return links, {k: object() for k in keys}, defaultdict(Counter, {k: Counter({"42001001": 1}) for k in keys}), {("X", keys[0], "exact")}


def test_suffixless_street_folds_into_unique_match():
    links, parsed, tmks, aliases = _setup(["926-A|KAIPII|", "926-A|KAIPII ST|"])
    assert _merge_missing_suffix(links, parsed, tmks, aliases) == 1
    assert set(links) == {"926-A|KAIPII ST|"} and len(links["926-A|KAIPII ST|"]) == 2
    assert aliases == {("X", "926-A|KAIPII ST|", "exact")}


def test_ambiguous_suffix_is_not_merged():
    links, parsed, tmks, aliases = _setup(["10|ALA MOANA|", "10|ALA MOANA BLVD|", "10|ALA MOANA PL|"])
    assert _merge_missing_suffix(links, parsed, tmks, aliases) == 0
    assert len(links) == 3


def test_different_house_or_unit_never_merged():
    links, parsed, tmks, aliases = _setup(["926|KAIPII|", "926-A|KAIPII ST|", "926|KAIPII ST|2"])
    assert _merge_missing_suffix(links, parsed, tmks, aliases) == 0


def test_unit_permit_is_secondary_for_parcel_and_other_units():
    from oahu_solar.ingest import link_addresses
    rec = {"joblocation_raw": "540 MANAWAI ST. UNIT 208", "address_raw": "540 MANAWAI ST Unit 1 Kapolei 96707",
           "jobaddress_raw": "540 MANAWAI ST Kapolei 96707"}
    links, _ = link_addresses(rec, [])
    assert links["540|MANAWAI ST|208"][3] == 0          # the job location's unit is the primary
    assert links["540|MANAWAI ST|1"][3] == 1            # another unit: shared, never Recorded on its own
    assert links["540|MANAWAI ST|"][3] == 1             # the unit-less parcel address: shared


def test_unitless_job_location_is_not_split_by_spelling():
    from oahu_solar.ingest import link_addresses
    rec = {"joblocation_raw": "926 KAIPII ST.", "address_raw": "926 KAIPII ST Kailua 96734", "jobaddress_raw": ""}
    links, _ = link_addresses(rec, [])
    assert list(links) == ["926|KAIPII ST|"]
