"""Regression tests built from real permit text found in dataset 4vab-c87q."""
import pytest

from oahu_solar import config as C
from oahu_solar.classify import (STATUS_CANCELLED, STATUS_COMPLETED, STATUS_ISSUED, STATUS_PENDING,
                                 STATUS_REVOKED, classify_permit, status_category, summarize_property)

CLOSED = "Permit application closed"


def cl(pu, ow, pv="N", solar="N", status=CLOSED):
    return classify_permit(pu, ow, pv, solar, status)


# ---------------------------------------------------------------- solar PV
@pytest.mark.parametrize("pu,ow,pv", [
    ("Single Family Dwelling", "Photovoltaic", "Y"),        # standard online PV permit
    ("SFD", "", "Y"),                                       # flag only, no text
    ("PV SOLAR", "", "N"),                                  # text only
    ("SFD | SOLAR PV", "", "N"),
    ("Single Family Dwelling", "PHOTO VOLTAIC", "N"),
    ("PV INSTALLATION", "", "N"),
    ("Rooftop Photovoltaic", "", "N"),
    ("SFD", "Microinverter replacement", "N"),
])
def test_solar_pv_detected(pu, ow, pv):
    c = cl(pu, ow, pv=pv)
    assert c.pv_install and not c.battery_install


@pytest.mark.parametrize("pu,ow,pv,solar", [
    ("Single Family Dwelling", "", "N", "Y"),               # solar flag without PV flag = solar water heater
    ("SFD", "SOLAR WATER HEATER", "N", "Y"),
    ("SFD", "Solar hot water", "N", "N"),
    ("SFD", "PVC drain line", "N", "N"),                    # 'PVC' must not match 'PV'
    ("SFD", "Electrical panel upgrade", "N", "N"),
    ("METER UPGRADE", "", "N", "N"),
])
def test_not_pv(pu, ow, pv, solar):
    c = cl(pu, ow, pv=pv, solar=solar)
    assert not c.pv_install


def test_solar_water_heater_flagged_as_thermal():
    c = cl("Single Family Dwelling", "", pv="N", solar="Y")
    assert c.solar_thermal and "SOLAR_FLAG_NOT_PV" in c.rules


# ---------------------------------------------------------------- battery
@pytest.mark.parametrize("pu,ow", [
    ("SFD", "BATTERY STORAGE"),
    ("PV & BATTERY", ""),
    ("PHOTOVOLTAIC W/ BATTERY STORAGE", ""),
    ("SFD", "BATTERY BACK-UP"),
    ("SINGLE FAMILY DWELLING", "(1) TESLA BATTERY"),
    ("POWERWALL BATTERY ADD-ON", ""),
    ("SINGLE FAMILY DWELLING", "(1) LG CHEM BATTERY"),
    ("SFD", "Battery energy storage system"),
    ("PV INSTALLATION W/ BATT", ""),
    ("PHOTOVOLTAIC W/ BATTER STORAGE", ""),                 # real typo
    ("SFD", "Enphase IQ Battery 10T"),
    ("SFD", "FranklinWH aPower"),
    ("SFD", "Generac PWRcell"),
])
def test_battery_detected(pu, ow):
    assert cl(pu, ow).battery_install


@pytest.mark.parametrize("pu,ow,rule", [
    ("Telecommunications", "Battery storage", "BATTERY_UNRELATED"),
    ("ANTENNA", "New battery storage", "BATTERY_UNRELATED"),
    ("FIRE ALARM", "PANEL/COMMUNICATOR BATTERY", "BATTERY_UNRELATED"),
    ("COMMERCIAL", "solar w/ battery gate operator", "BATTERY_UNRELATED"),
    ("SFD", "Smoke detector battery replacement", "BATTERY_UNRELATED"),
    ("OFFICE", "Emergency lighting batteries", "BATTERY_UNRELATED"),
    ("PV SYSTEM (NO BATTERY)", "", "BATTERY_NEGATED"),
    ("SFD", "PV system, battery-ready inverter", "BATTERY_NEGATED"),
    ("SFD", "PV with provisions for future battery", "BATTERY_NEGATED"),
    ("SFD", "battery compatible inverter", "BATTERY_NEGATED"),
])
def test_battery_mentions_excluded(pu, ow, rule):
    c = cl(pu, ow)
    assert not c.battery_install and c.battery_excluded and rule in c.rules


def test_combined_pv_and_battery():
    c = cl("SFD - PV & Battery", "", pv="N")
    assert c.pv_install and c.battery_install


def test_battery_only_suppresses_pv():
    c = cl("SFD", "SOLAR PV BATTERY ONLY", pv="Y")
    assert c.battery_install and not c.pv_install


# ---------------------------------------------------------------- removals
@pytest.mark.parametrize("pu,ow", [
    ("SINGLE FAMILY DWELLING", "REMOVAL OF EX. PV"),
    ("RESIDENTIAL", "REMOVAL OF PV MODULES"),
    ("SINGLE FAMILY DWELLING", "REMOVE PANELS"),
])
def test_pv_removal(pu, ow):
    c = cl(pu, ow, pv="Y")
    assert c.pv_removal and not c.pv_install


def test_pv_and_battery_removal():
    c = cl("SINGLE FAMILY DWELLING", "REMOVE PANELS, INVERTERS AND BATTERY")
    assert c.pv_removal and c.battery_removal and not c.battery_install


@pytest.mark.parametrize("pu,ow", [
    ("Telecommunications", "Battery Cabinet Removal"),
    ("CARPORT / STORAGE", "DEMO EX./ BUILD NEW CARPORT"),
    ("FUEL STORAGE TANK", "STORAGE TANK REMOVAL"),
    ("SFD", "Remove electrical panel"),
    ("TWO FAMILY DETACHED", ""),                     # 'DETACHED' is not a removal
])
def test_not_removals(pu, ow):
    c = cl(pu, ow)
    assert not c.pv_removal and not c.battery_removal


def test_remove_and_reinstall_is_existing_pv():
    c = cl("SFD", "R&R PV panels for reroof")
    assert c.pv_reinstall and not c.pv_removal


def test_unrelated_electrical():
    c = cl("SFD", "ELECTRICAL METER UPGRADE", pv="N", solar="N")
    assert not c.relevant and c.reason == "no solar PV or battery indicators"


# ---------------------------------------------------------------- status
@pytest.mark.parametrize("status,cat", [
    ("Permit application closed", STATUS_COMPLETED),
    ("Inspection(s) in Progress", STATUS_ISSUED),
    ("Plans review in progress", STATUS_PENDING),
    ("Permit approved to issue", STATUS_PENDING),
    ("Job Cancelled", STATUS_CANCELLED),
    ("Denied", STATUS_CANCELLED),
    ("Permit revoked", STATUS_REVOKED),
])
def test_status_categories(status, cat):
    assert status_category(status) == cat


# ---------------------------------------------------------------- property summaries
def P(date, status=STATUS_COMPLETED, **kw):
    base = dict(pv_install=False, pv_removal=False, pv_reinstall=False, pv_expansion=False,
                battery_install=False, battery_removal=False, status_category=status,
                status_label=status, permit_date=date, contractor_name="ACME SOLAR", shared=False)
    base.update(kw)
    return base


def test_solar_no_battery():
    s = summarize_property([P("2012-05-01", pv_install=True), P("2015-01-01", pv_install=True)])
    assert s.classification == C.CLS_SOLAR_NO_BATTERY
    assert s.first_solar_date == "2012-05-01" and s.latest_solar_date == "2015-01-01"


def test_solar_and_battery():
    s = summarize_property([P("2012-05-01", pv_install=True), P("2021-01-01", battery_install=True)])
    assert s.classification == C.CLS_SOLAR_AND_BATTERY and s.latest_battery_date == "2021-01-01"


def test_battery_without_solar():
    s = summarize_property([P("2018-03-07", battery_install=True)])
    assert s.classification == C.CLS_BATTERY_NO_SOLAR


def test_issued_only_is_uncertain():
    s = summarize_property([P("2024-01-01", status=STATUS_ISSUED, pv_install=True)])
    assert s.classification == C.CLS_UNCERTAIN and s.solar_status == "Uncertain"


def test_cancelled_only_is_uncertain():
    s = summarize_property([P("2012-01-01", status=STATUS_CANCELLED, pv_install=True)])
    assert s.classification == C.CLS_UNCERTAIN


def test_completed_plus_cancelled_duplicate_is_recorded_with_flag():
    s = summarize_property([P("2012-01-01", pv_install=True),
                            P("2011-12-01", status=STATUS_REVOKED, pv_install=True)])
    assert s.classification == C.CLS_SOLAR_NO_BATTERY and s.review_flags


def test_removal_forces_review():
    s = summarize_property([P("2012-01-01", pv_install=True), P("2020-01-01", pv_removal=True)])
    assert s.classification == C.CLS_UNCERTAIN and "solar PV removal record" in s.review_flags


def test_shared_address_permit_is_uncertain():
    s = summarize_property([P("2012-01-01", pv_install=True, shared=True)])
    assert s.solar_status == "Uncertain"


def test_no_permits():
    assert summarize_property([]).classification == C.CLS_NONE


def test_online_pv_permit_with_blank_description():
    # A2022-05-1430 (87-890 Hakeakea St): open data has blank text, solarvpinstallation=N, solar=Y,
    # electrical=Y, plumbing=N. DPP's page says "New Solar Photovoltaic Installation with Battery Storage".
    c = classify_permit("Single Family Dwelling", "", "N", "Y", "Permit application closed", "Y", "N")
    assert c.pv_install and not c.solar_thermal and "SOLAR_FLAG_ELECTRICAL" in c.rules


def test_solar_water_heater_needs_plumbing_stays_thermal():
    c = classify_permit("Single Family Dwelling", "", "N", "Y", "Permit application closed", "Y", "Y")
    assert not c.pv_install and c.solar_thermal
    c = classify_permit("SFD", "SOLAR WATER HEATER", "N", "Y", "Permit application closed", "Y", "N")
    assert not c.pv_install and c.solar_thermal
