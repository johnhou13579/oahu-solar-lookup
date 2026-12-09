import pytest

from oahu_solar.normalize import format_tmk, normalize_tmk, parse_address, tmk_consistent


@pytest.mark.parametrize("raw", [
    "91-123 Example Street",
    "91-123 EXAMPLE ST",
    "91-123 Example St, Ewa Beach, HI 96706",
    "  91-123   example   st.  ",
    "91 - 123 Example St",
    "91–123 Example Street",                # en dash
    "91-123 EXAMPLE ST EWA BEACH 96706",
    "91-123 Example St, Ewa Beach, Hawaii 96706-1234",
])
def test_spec_variants_resolve_to_same_key(raw):
    assert parse_address(raw).key == "91-123|EXAMPLE ST|"


def test_hyphen_is_preserved_not_merged():
    assert parse_address("91-123 Example St").house == "91-123"
    assert parse_address("91123 Example St").house == "91123"
    assert parse_address("91123 Example St").key != parse_address("91-123 Example St").key


def test_leading_zero_after_hyphen_is_same_house():
    assert parse_address("41-037 KAULU ST").key == parse_address("41-37 Kaulu Street").key == "41-37|KAULU ST|"


@pytest.mark.parametrize("raw,key", [
    ("1234 Kaʻahumanu St", "1234|KAAHUMANU ST|"),          # okina
    ("1234 Ka‘ahumanu St", "1234|KAAHUMANU ST|"),          # left quote used as okina
    ("1234 Ka'ahumanu St", "1234|KAAHUMANU ST|"),
    ("2803 Pacific Heights Road", "2803|PACIFIC HTS RD|"),
    ("45-123 Kamehameha Highway, Kaneohe HI 96744", "45-123|KAM HWY|"),
    ("700 N NIMITZ HWY Honolulu / Kapalama 96817", "700|N NIMITZ HWY|"),
    ("3058 WAIPUNA RISE Honolulu / Makiki 96822", "3058|WAIPUNA RISE|"),
    ("91-1146 WAIPUHIA ST -- LOT E134 (5854 SF)", "91-1146|WAIPUHIA ST|"),
    ("1234 Mānoa Rd", "1234|MANOA RD|"),                      # macron
])
def test_hawaiian_names_suffixes_and_noise(raw, key):
    assert parse_address(raw).key == key


@pytest.mark.parametrize("raw,key", [
    ("91-1641 HONOULIULI ST UNIT 33 EWA BEACH 96706", "91-1641|HONOULIULI ST|33"),
    ("91-1641 Honouliuli St #33", "91-1641|HONOULIULI ST|33"),
    ("91-1641 Honouliuli St Apt 33", "91-1641|HONOULIULI ST|33"),
    ("91-1641 Honouliuli St, Apt. 33, Ewa Beach, HI", "91-1641|HONOULIULI ST|33"),
    ("55 ALA KIMO DR-6B", "55|ALA KIMO DR|6B"),
    ("98-1391 NOLA ST. 15C PEARL CITY HI 96782", "98-1391|NOLA ST|15C"),
    ("1020 AE ST KAPOLEI BLDG J", "1020|AE ST|BLDGJ"),
])
def test_units(raw, key):
    assert parse_address(raw).key == key


@pytest.mark.parametrize("raw,house", [
    ("335B Oneawa St", "335-B"), ("335-B Oneawa St", "335-B"), ("335 B Oneawa St", "335-B"),
    ("1106 - A AULD LN", "1106-A"), ("46-257/A HAIKU RD", "46-257-A"), ("87-1950-A PAKEKE ST", "87-1950-A"),
])
def test_letter_suffix_house_numbers(raw, house):
    assert parse_address(raw).house == house


def test_letter_suffix_and_unit_alternates():
    p = parse_address("335 Oneawa St Unit B")
    assert ("335-B", "ONEAWA ST", "") in p.alternates
    q = parse_address("335-B Oneawa St")
    assert ("335", "ONEAWA ST", "B") in q.alternates


@pytest.mark.parametrize("raw", ["***TEMP ADDRESS***", "", "Kapolei", "TBD"])
def test_unparseable(raw):
    assert not parse_address(raw).valid


def test_tmk_parsing():
    assert normalize_tmk("91038107") == ["91038107"]
    assert normalize_tmk("9-1-038:107") == ["91038107"]
    assert normalize_tmk("(1) 9-1-038-107") == ["91038107"]
    assert normalize_tmk("*133850 , 21055001") == ["21055001"]   # '*' ids are not TMKs
    assert normalize_tmk("34007018, 34007016") == ["34007018", "34007016"]
    assert format_tmk("91038107") == "9-1-038:107"


def test_tmk_consistency_zone_check():
    assert tmk_consistent(parse_address("91-823 LAWALU PL"), "91038107") is True
    assert tmk_consistent(parse_address("92-104 WAIALII PL"), "91057009") is None   # neighbouring section
    assert tmk_consistent(parse_address("91-823 LAWALU PL"), "41038107") is False  # different zone
    assert tmk_consistent(parse_address("1228 ULUNAHELE ST"), "42032050") is None   # Kailua plain numbers
    assert tmk_consistent(parse_address("3058 WAIPUNA RISE"), "29041012") is True


# --- Clerk free-text appended to real job locations (all strings taken from the dataset) ---
@pytest.mark.parametrize("raw,key", [
    ("1280 MILOIKI ST Unit A  Honolulu / Hawaii Kai 96825\n***5/21/20 SEE NOTES TAB WHEN ISSUE PERMIT", "1280|MILOIKI ST|A"),
    ("2045 LAUWILIWILI ST - BLDG 1 -- LOTS 8291, 8025, 13479 (11.871 AC)", "2045|LAUWILIWILI ST|BLDG1"),
    ('1026 KUEKUE ST - LOT #60 - MODEL S-9 "A" w/ OPTIONS 2 & 4', "1026|KUEKUE ST|"),
    ("1003 MAKEPONO ST -  LOT #88-A (19,162 SF)", "1003|MAKEPONO ST|"),
    ("85-295 KAUIOKALANI PLACE -- LOT 3", "85-295|KAUIOKALANI PL|"),
    ("1001 Liliha Street Bldg #12", "1001|LILIHA ST|BLDG12"),
    ("94-798 LUMIAINA STREET BLDG 3 UNIT 306", "94-798|LUMIAINA ST|BLDG3-306"),
    ("891 KAMAAHA AVE - BLDG C-9 - CARPORT", "891|KAMAAHA AVE|BLDGC-9"),
    ("92-755 WELO ST KAPOLEI 96707 SEE NOTES", "92-755|WELO ST|"),
    ("1462 ALANI ST SEE NOTES TAB- B4 ISSUANCE 10/01/08", "1462|ALANI ST|"),
    ("91-1689 FRANKLIN D ROOSEVELT BLDG #4045    UNIT A & D", "91-1689|FRANKLIN D ROOSEVELT|BLDG4045-A"),
    ("92-538 Hoanu Street Makakilo/Kapolei/Honokai Hale, HI", "92-538|HOANU ST|"),
    ("1234 LOTUS ST", "1234|LOTUS ST|"),          # 'LOT' inside a word is untouched
])
def test_clerk_noise_stripped(raw, key):
    assert parse_address(raw).key == key


@pytest.mark.parametrize("raw,key", [
    ("1000 AUAHI ST - KOULA SITEWORK", "1000|AUAHI ST|"),
    ("91-1179 PEKAU STREET - SALES", "91-1179|PEKAU ST|"),
    ("87-1030 NAAKAWELOLA STREET / SALES", "87-1030|NAAKAWELOLA ST|"),
    ("51-302 51-302/A KEKIO RD", "51-302-A|KEKIO RD|"),
    ("1234 ALA KIMO DR - 6B", "1234|ALA KIMO DR|6B"),
    ("99 FOO ST - A", "99|FOO ST|A"),
])
def test_descriptive_tails_trimmed_but_units_kept(raw, key):
    assert parse_address(raw).key == key


@pytest.mark.parametrize("raw,key", [
    ("94-333 MOKUOLA STREET DONNA M TO SUBMIT TAX SET/PRF", "94-333|MOKUOLA ST|"),
    ("91-61 PARISH DR EWA BEACH 96706 - FRONT DWELLING", "91-61|PARISH DR|"),
    ("94-201 LUMIAINA PL E/105", "94-201|LUMIAINA PL|E105"),
    ("1234 ST LOUIS DR", "1234|ST LOUIS DR|"),
])
def test_notes_after_street(raw, key):
    assert parse_address(raw).key == key


def test_unit_before_street():
    assert parse_address("44-121 #1 LAHA STREET").key == "44-121|LAHA ST|1"
    assert parse_address("44-121 LAHA ST Kaneohe 96744 #1").key == "44-121|LAHA ST|1"


@pytest.mark.parametrize("raw,key", [
    ("3820 & 3820/A NOEAU ST", "3820|NOEAU ST|"),
    ("2877 KALAKAUA UNIT 405 & 406 HONOLULU / WAIKIKI 96815", "2877|KALAKAUA|405"),
    ('59-601 BLDG. "D" KE IKI RD', "59-601|KE IKI RD|BLDGD"),
    ("827 ALDER ST UNIT 2 & 3 HONOLULU / DOWNTOWN 96814", "827|ALDER ST|2"),
])
def test_multi_house_unit_and_quoted_building(raw, key):
    assert parse_address(raw).key == key
