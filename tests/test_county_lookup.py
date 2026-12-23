import pytest
from oahu_solar import county_lookup as C

find_parcels = C.find_parcels
archive_rows = C.archive_rows


@pytest.fixture(autouse=True)
def isolate_sources(monkeypatch):
    monkeypatch.setattr(C, 'find_parcels', lambda street, area='rowland': [])
    monkeypatch.setattr(C, 'archive_rows', lambda apn, documents=False: [])


def record(number='P1', address=' 1724 Hollandale Avenue, Rowland Heights CA 91748', **kw):
    return {'attributes': dict(MODULENAME='PermitManagement', CASENUMBER=number,
            MAIN_ADDRESS=address, MAIN_AIN='123', WORKCLASS_NAME='Roof Mount Residential',
            DESCRIPTION='PV with Powerwall', STATUS='Finaled', ISSUANCE_DATE=1609459200000,
            COMPLETE_DATE=1640995200000, **kw)}


def test_normalize():
    assert C.street_address('1724 Hollandale Ave., Rowland Heights, CA 91748') == C.street_address(
        ' 1724 Hollandale Avenue Rowland Heights CA 91748')


def test_exact_match_and_parcel_join(monkeypatch):
    first = record()
    other = record('OTHER', '11724 Hollandale Avenue, Rowland Heights CA 91748')
    monkeypatch.setattr(C.LA, '_get', lambda q: [first, other] if 'LIKE' in q else [first])
    r = C.lookup('1724 Hollandale Ave')
    assert len(r['permits']) == 1
    assert r['solar_issued'] == '2021-01-01'
    assert r['solar_completed'] == '2022-01-01'
    assert r['battery_same_permit']


def test_missing_is_unknown(monkeypatch):
    monkeypatch.setattr(C.LA, '_get', lambda q: [])
    r = C.lookup('1724 Hollandale Ave')
    assert not r['matched'] and not r['solar_issued'] and not r['battery']


def test_canceled_and_application_do_not_confirm_installation(monkeypatch):
    f = record(); f['attributes'].update(STATUS='Canceled', ISSUANCE_DATE=None, APPLY_DATE=1609459200000)
    monkeypatch.setattr(C.LA, '_get', lambda q: [f])
    r = C.lookup('1724 Hollandale Ave')
    assert not r['solar_issued'] and not r['solar_completed'] and not r['battery']
    assert r['permits'][0]['Excluded']


def test_issued_completion_field_is_not_final(monkeypatch):
    f = record(); f['attributes']['STATUS'] = 'Issued'
    monkeypatch.setattr(C.LA, '_get', lambda q: [f])
    assert not C.lookup('1724 Hollandale Ave')['solar_completed']


def test_solaris_roof_is_not_pv(monkeypatch):
    f = record(); f['attributes'].update(WORKCLASS_NAME='Repair/Replacement', DESCRIPTION='CERTAINTEED SOLARIS SHINGLES')
    monkeypatch.setattr(C.LA, '_get', lambda q: [f])
    assert not C.lookup('1724 Hollandale Ave')['permits']


def test_hollandale_legacy_only(monkeypatch):
    monkeypatch.setattr(C.LA, '_get', lambda q: [])
    monkeypatch.setattr(C, 'find_parcels', lambda street, area='rowland': [{'AIN': '8276018018', 'SitusCity': 'LA PUENTE CA'}])
    historic = {'Permit ID': 'CB 1902050002', 'Permit Address': '1729  HOLLANDALE AV',
                'App Status': 'Finalized', 'App Disposition': 'Normal',
                'Date App Init': '2019/02/05', 'Date Permit Issued': '2019/02/08',
                'Date Permit Finalized': '2019/03/04',
                'Work Description': 'NEW 5.22 KW ROOF PV SOLAR SYSTEM - 18 PANELS'}
    monkeypatch.setattr(C, 'archive_rows', lambda apn, documents=False: [] if documents else [historic])
    r = C.lookup('1729 Hollandale Ave, Rowland Heights, CA 91748')
    assert r['matched'] and r['apns'] == ['8276018018']
    assert r['solar_issued'] == '2019-02-08' and r['solar_completed'] == '2019-03-04'
    assert not r['battery']
    assert r['permits'][0]['Source'] == 'Historical Permit Viewer'


def test_parcel_matching_uses_street_and_zip_not_postal_city(monkeypatch):
    def query(url, params):
        assert "91748" in params['where'] and 'SitusCity' not in params['where']
        return {'features': [{'attributes': {'AIN': '1', 'SitusAddress': '1729 HOLLANDALE AVE'}},
                             {'attributes': {'AIN': '2', 'SitusAddress': '1729 HOLLANDALE CT'}}]}
    monkeypatch.setattr(C, '_json', query)
    assert find_parcels('1729 HOLLANDALE AVE') == [{'AIN': '1', 'SitusAddress': '1729 HOLLANDALE AVE'}]


def test_source_outage_keeps_historical_results(monkeypatch):
    monkeypatch.setattr(C, 'find_parcels', lambda street, area='rowland': [{'AIN': '123'}])
    def unavailable(q):
        raise RuntimeError('offline')
    monkeypatch.setattr(C.LA, '_get', unavailable)
    monkeypatch.setattr(C, 'archive_rows', lambda apn, documents=False: [] if documents else [{
        'Permit ID': 'BAT1', 'Work Description': 'INSTALL ENERGY STORAGE BATTERY',
        'App Status': 'Issued', 'Date Permit Issued': '2020/01/01'}])
    r = C.lookup('1729 Hollandale Ave')
    assert r['battery'] and r['warnings']
    assert any(s['Status'] == 'Unavailable' for s in r['sources'])


def test_historical_finalized_and_excluded():
    r = C.historical_permit({'Work Description': 'NEW PV WITH BATTERY', 'App Status': 'Canceled',
                             'Date Permit Issued': 'bad date'}, '123')
    assert r['Excluded'] and not r['Issued'] and r['Type'] == 'solar+battery'


def test_archive_columns_and_scan_links(monkeypatch):
    monkeypatch.setattr(C, '_json', lambda u, p: {'results': [{'linkedData': {
        'columns': ['Permit ID', 'Work Description'], 'rows': [{'row': ['PV1', 'PV SYSTEM']}]}}]})
    assert archive_rows('123') == [{'Permit ID': 'PV1', 'Work Description': 'PV SYSTEM'}]


def test_mirrored_modern_permit_is_not_duplicated(monkeypatch):
    monkeypatch.setattr(C.LA, '_get', lambda q: [record()])
    monkeypatch.setattr(C, 'archive_rows', lambda apn, documents=False: [] if documents else [{
        'Permit ID': 'P1', 'Work Description': 'PV with Powerwall', 'App Status': 'Finaled',
        'Date Permit Issued': '2021/01/01', 'Date Permit Finalized': '2022/01/01'}])
    r = C.lookup('1724 Hollandale Ave')
    assert len(r['permits']) == 1
    assert r['permits'][0]['Source'] == 'EPIC-LA; Historical Permit Viewer'


def test_unique_street_suffix_correction():
    rows = [{'address': '19369 SPRINGPORT DRIVE'}, {'address': '19369 SPRINGPORT MEADOWS DR'},
            {'address': '19368 SPRINGPORT DR'}]
    assert C.match_addresses(rows, '19369 SPRINGPORT ST', lambda r: r['address']) == rows[:1]
    assert C.match_addresses(rows, '19369 SPRINGPORT', lambda r: r['address']) == rows[:1]


def test_suffix_ambiguity_requires_exact_address():
    rows = [{'address': '19369 SPRINGPORT DR'}, {'address': '19369 SPRINGPORT CT'}]
    with pytest.raises(C.AmbiguousAddress, match='exact address'):
        C.match_addresses(rows, '19369 SPRINGPORT ST', lambda r: r['address'])
    assert C.match_addresses(rows, '19369 SPRINGPORT CT', lambda r: r['address']) == rows[1:]


def test_suffix_correction_preserves_units_and_directions():
    rows = [{'address': '19369 N SPRINGPORT DR'}, {'address': '19369 SPRINGPORT DR UNIT 2'}]
    assert not C.match_addresses(rows, '19369 SPRINGPORT ST', lambda r: r['address'])


def test_springport_lookup_corrects_address_and_returns_legacy_pv(monkeypatch):
    monkeypatch.setattr(C, '_json', lambda u, p: {'features': [{'attributes': {
        'AIN': '8276004031', 'SitusAddress': '19369 SPRINGPORT DR'}}]})
    monkeypatch.setattr(C, 'find_parcels', find_parcels)
    monkeypatch.setattr(C.LA, '_get', lambda q: [])
    monkeypatch.setattr(C, 'archive_rows', lambda apn, documents=False: [] if documents else [{
        'Permit ID': 'CB 1712270014', 'Permit Address': '19369 SPRINGPORT DR',
        'Work Description': 'NEW 6.55 KW ROOF PV SOLAR SYSTEM - 23 PANELS', 'App Status': 'Finalized',
        'Date Permit Issued': '2018/01/09', 'Date Permit Finalized': '2018/04/13'}])
    r = C.lookup('19369 Springport St')
    assert r['requested_address'] == '19369 SPRINGPORT ST'
    assert r['address'] == '19369 SPRINGPORT DR'
    assert r['solar_issued'] == '2018-01-09' and r['solar_completed'] == '2018-04-13'


def test_walnut_full_address_does_not_strip_walnut_street_name():
    assert C.street_address('1834 Walnut Leaf Drive, Walnut, CA 91789') == '1834 WALNUT LEAF DR'
    assert C.street_address('1834 Walnut Leaf Drive Walnut CA 91789') == '1834 WALNUT LEAF DR'
    assert C.street_address('123 Walnut Ave') == '123 WALNUT AVE'


def test_walnut_parcels_query_correct_zip(monkeypatch):
    def query(url, params):
        assert "91789" in params['where'] and '91748' not in params['where']
        return {'features': [{'attributes': {'AIN': '8764013007', 'SitusAddress': '1834 WALNUT LEAF DR'}}]}
    monkeypatch.setattr(C, '_json', query)
    assert find_parcels('1834 WALNUT LEAF ST', 'walnut')[0]['AIN'] == '8764013007'


def test_walnut_uses_selected_area_and_retains_battery_evidence(monkeypatch):
    def permits(q):
        if 'LIKE' in q:
            assert 'WALNUT CA' in q and '91789' in q and '91748' not in q
        return [record(address='1834 Walnut Leaf Drive, Walnut CA 91789')]
    monkeypatch.setattr(C.LA, '_get', permits)
    r = C.lookup('1834 Walnut Leaf Drive, Walnut, CA 91789', 'walnut')
    assert r['city'] == 'Walnut' and r['area'] == 'walnut'
    assert r['battery'] and r['solar_issued']
    with pytest.raises(ValueError, match='matching area'):
        C.lookup('1834 Walnut Leaf Drive, Walnut, CA 91789', 'rowland')


def test_direction_is_not_used_as_street_search_term(monkeypatch):
    def query(url, params):
        assert "upper(SitusStreet) LIKE '%GOLD%'" in params['where']
        assert "LIKE '%S%'" not in params['where']
        return {'features': [
            {'attributes': {'AIN': '8763024026', 'SitusAddress': '1559 S GOLD CANYON DR'}},
            {'attributes': {'AIN': 'other', 'SitusAddress': '1559 N GOLD CANYON DR'}}]}
    monkeypatch.setattr(C, '_json', query)
    assert find_parcels('1559 S GOLD CANYON', 'diamondbar') == [
        {'AIN': '8763024026', 'SitusAddress': '1559 S GOLD CANYON DR'}]


def test_directional_address_epic_search_and_exact_match(monkeypatch):
    def get(q):
        if 'LIKE' in q:
            assert "LIKE '%GOLD%'" in q
            return [record(address='1559 S Gold Canyon Drive, Diamond Bar CA 91789'),
                    record('OTHER', address='1559 N Gold Canyon Drive, Diamond Bar CA 91789')]
        return []
    monkeypatch.setattr(C.LA, '_get', get)
    monkeypatch.setattr(C.DB, 'lookup', lambda apn, address: [])
    r = C.lookup('1559 s gold canyon', 'diamondbar')
    assert r['matched'] and r['address'] == '1559 S GOLD CANYON DR'
    assert len(r['permits']) == 1 and r['permits'][0]['Permit'] == 'P1'


def test_direction_without_street_is_invalid():
    with pytest.raises(ValueError, match='street name'):
        C.search_terms('1559 S')
