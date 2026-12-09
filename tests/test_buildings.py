from oahu_solar.buildings import house_number, house_point

HOUSE, GARAGE = ("", 21.40600, -158.17520, 3104.0), ("", 21.40601, -158.17505, 250.0)


def test_largest_building_is_the_house():
    assert house_point([GARAGE, HOUSE], "87-890", "", homes_on_lot=1) == (21.40600, -158.17520)


def test_address_match_wins_over_size():
    a = ("87-890", 21.1, -158.1, 900.0)
    b = ("87-892", 21.2, -158.2, 3000.0)
    assert house_point([a, b], "87-890", "", homes_on_lot=2) == (21.1, -158.1)


def test_several_houses_without_addresses_keep_lot_center():
    assert house_point([GARAGE, HOUSE], "87-890", "", homes_on_lot=2) is None


def test_condo_unit_uses_the_building():
    assert house_point([HOUSE], "87-890", "A", homes_on_lot=4) == (21.40600, -158.17520)


def test_no_buildings_keeps_lot_center():
    assert house_point([], "87-890", "", homes_on_lot=1) is None


def test_house_number_from_city_address():
    assert house_number("91-5408 KAPOLEI PKWY Unit 48") == "91-5408"
    assert house_number("41-037 KALANIANAOLE HWY") == "41-37"
    assert house_number(None) == ""
