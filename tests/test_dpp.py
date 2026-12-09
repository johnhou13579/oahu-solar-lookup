"""Offline tests for the DPP helpers (no network)."""
from oahu_solar import dpp


def test_split_house_for_dpp_form():
    assert dpp.split_house("87-890") == ("87", "890", "")
    assert dpp.split_house("926-A") == ("", "926", "A")
    assert dpp.split_house("41-37-B") == ("41", "37", "B")
    assert dpp.split_house("4999") == ("", "4999", "")


def test_street_name_without_type():
    assert dpp.street_name_only("HAKEAKEA ST") == "HAKEAKEA"
    assert dpp.street_name_only("KAM HWY") == "KAM"
    assert dpp.street_name_only("ALA MOANA BLVD") == "ALA MOANA"


def test_description_drops_names_keeps_work():
    d = ("(BP #879161) ON-LINE PERMIT [TMK: 87020045] SOARES, ETHEL - New Solar Photovoltaic Installation "
         "with Battery Storage PV MODULE COUNT: 20")
    assert dpp.clean_description(d).startswith("New Solar Photovoltaic Installation with Battery Storage")
    assert "SOARES" not in dpp.clean_description(d)
    assert dpp.clean_description("SOARES - AD,EL") == "AD,EL"


def test_battery_and_pv_detection():
    p = dpp.DPPPermit("POSSE Building Permit", "A2022-05-1430", "879161",
                      "New Solar Photovoltaic Installation with Battery Storage", "Permit application closed",
                      "May 24, 2022", "May 24, 2022")
    assert p.mentions_battery and p.mentions_pv
    q = dpp.DPPPermit("x", "", "", "SOLAR WATER HEATER", "Completed", "", "")
    assert not q.mentions_battery and not q.mentions_pv
    assert dpp.DPPPermit("x", "", "", "Tesla Powerwall 2 install", "", "", "").mentions_battery


def test_parse_permit_table():
    html = """<table><tr><th>Permit Type</th><th>Application No.</th></tr>
    <tr><td><img></td><td>Building Permits (PRIM)</td><td>A1994-08-0094</td><td>356175</td>
        <td>SOARES - AD,EL</td><td>Completed</td><td>Aug 3, 1994</td><td>Aug 3, 1994</td></tr>
    <tr><td><img></td><td>POSSE Building Permit</td><td>A2022-05-1430</td><td>879161</td>
        <td>X - New Solar Photovoltaic Installation with Battery Storage</td><td>Permit application closed</td>
        <td>May 24, 2022</td><td>May 24, 2022</td></tr></table>"""
    ps = dpp.parse_permit_table(html)
    assert [p.application_no for p in ps] == ["A1994-08-0094", "A2022-05-1430"]
    assert ps[1].mentions_battery and not ps[0].mentions_battery


def test_description_drops_address_and_owner_before_work():
    d = "[TMK: 92019011] [CEP] 92-661 MAKAKILO DR C/13 // Dwayne Dela Pena - NEW (18) MODULE PV SYSTEM W/ BATTERY"
    out = dpp.clean_description(d)
    assert out.startswith("NEW (18) MODULE PV SYSTEM") and "Pena" not in out
    d2 = "[TMK: 34021024] 2801-L2 LAI RD (DWELLING B) // INOUYE RESIDENCE - NEW SOLAR PV WITH (21) MODULES"
    assert dpp.clean_description(d2).startswith("NEW SOLAR PV WITH")


def test_panel_count_forms():
    assert dpp.panel_count("PV MODULE COUNT: 20 PV INVERTER COUNT: 1") == 20
    assert dpp.panel_count("PV Mfr & Model No.: REC 255PE(BLK) MODULES ; COUNT: 29 Inverter Mfr") == 29
    assert dpp.panel_count("New 22 panel PV system") == 22
    assert dpp.panel_count("NEW (18) MODULE PV SYSTEM") == 18
    assert dpp.panel_count("New Solar Photovoltaic Installation") is None


def test_short_description_drops_spec_sheet():
    from oahu_solar.ui.quick import short_desc
    d = ("New Solar Photovoltaic Installation PV Mfr & Model No.: REC 255PE(BLK) MODULES ; COUNT: 29 "
         "Inverter Mfr & Model No.: SOLAREDGE")
    assert short_desc(d) == "New Solar Photovoltaic Installation"
    d2 = "New Solar Photovoltaic Installation with Battery Storage PV MODULE COUNT: 20 PV INVERTER COUNT: 1"
    assert short_desc(d2) == "New Solar Photovoltaic Installation with Battery Storage"


def test_permits_tab_form_posts_to_property_page():
    from oahu_solar import dpp
    url = "https://dppweb.honolulu.gov/DPPWeb/Default.aspx?PossePresentation=TaxMapKey&PosseObjectId=295531"
    h = dpp.permits_tab_form(url, "🏛 City permits")
    assert 'method="post"' in h and 'target="_blank"' in h
    assert "PosseObjectId=295531" in h and "&amp;" in h  # URL is HTML-escaped inside the attribute
    assert 'name="paneid" value="713949"' in h and 'name="functiondef" value="3"' in h


def test_owner_name():
    from oahu_solar.dpp import owner_name
    assert owner_name("(BP #879161) ON-LINE PERMIT [TMK: 87020045] SOARES, ETHEL - New Solar Photovoltaic "
                      "Installation with Battery Storage") == "Ethel Soares"
    assert owner_name("92-661 MAKAKILO DR C/13 // Dwayne Dela Pena - NEW PV") == "Dwayne Dela Pena"
    assert owner_name("NEW PV SYSTEM 7.2 KW - ROOF MOUNT") == ""
    assert owner_name("Install 20 panels") == ""


def test_format_owner():
    from oahu_solar.dpp import format_owner
    assert format_owner("CHEN,DAIFANG") == "Daifang Chen"
    assert format_owner("SOARES,ETHEL J TR") == "Ethel J Soares (trust)"
    assert format_owner("SUEDA,DEAN T/WANDA C TR") == "Dean T & Wanda C Sueda (trust)"
