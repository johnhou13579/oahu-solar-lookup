from pathlib import Path
import pytest
from oahu_solar import diamondbar_lookup as D, county_lookup as C

FIXTURE = Path(__file__).parent / 'fixtures/diamondbar_calbourne_permits.html'
SUMMARY = '''Application Status PR20170017225 Application Status: Finalled
Application Date: 09/18/2017 Issued Date: 09/22/2017 Date Finalled: 01/08/2018'''


def test_cityview_extracts_pv_and_final_date(monkeypatch):
    monkeypatch.setattr(D.LA.A, '_get', lambda url, timeout=30:
                        (FIXTURE.read_text() if 'PropertyReview' in url else SUMMARY).encode())
    rows = D.lookup('8762029010', '1149 CALBOURNE DR')
    assert len(rows) == 1
    assert rows[0]['Permit'] == 'PR20170017225'
    assert rows[0]['Issued'] == '2017-09-22' and rows[0]['Completed'] == '2018-01-08'
    assert rows[0]['Type'] == 'solar'


def test_missing_table_is_source_error():
    with pytest.raises(RuntimeError):
        D.property_permits('<html>Please sign in</html>')


def test_walnut_postal_parcel_routes_to_diamondbar(monkeypatch):
    monkeypatch.setattr(C, 'find_parcels', lambda street, area: [{
        'AIN': '8762029010', 'SitusAddress': '1149 CALBOURNE DR', 'SitusCity': 'DIAMOND BAR CA'}])
    monkeypatch.setattr(C.LA, '_get', lambda q: [])
    monkeypatch.setattr(C, 'archive_rows', lambda apn, documents=False: [])
    monkeypatch.setattr(D.LA.A, '_get', lambda url, timeout=30:
                        (FIXTURE.read_text() if 'PropertyReview' in url else SUMMARY).encode())
    r = C.lookup('1149 Calbourne Dr', 'walnut')
    assert r['city'] == 'Diamond Bar'
    assert r['solar_issued'] == '2017-09-22' and r['solar_completed'] == '2018-01-08'
    assert not r['battery']
    assert any('Diamond Bar CityView' in s['Source'] for s in r['sources'])


def test_ess_classification_and_detail_failure(monkeypatch):
    def get(url, timeout=30):
        if 'PropertyReview' in url:
            return FIXTURE.read_text().replace('Roof mounted solar - 24 panels - 6.72 KW', 'PV WITH ESS').encode()
        raise RuntimeError('offline')
    monkeypatch.setattr(D.LA.A, '_get', get)
    r = D.lookup('8762029010', '1149 CALBOURNE DR')[0]
    assert r['Type'] == 'solar+battery'
    assert r['Detail warning'] and not r['Completed']


FLINTGATE = Path(__file__).parent / 'fixtures/diamondbar_flintgate_permits.html'


def test_fallback_requires_exact_address():
    markup = FLINTGATE.read_text()
    assert D.address_matches(markup, '20489 Flintgate Drive')
    assert not D.address_matches(markup, '20490 Flintgate Drive')
    assert not D.address_matches(markup, '20489 Flintgate Drive Unit 2')


def test_changed_parcel_and_expired_issued_solar(monkeypatch):
    monkeypatch.setattr(C, 'find_parcels', lambda street, area: [{
        'AIN': '8762034028', 'SitusAddress': '20489 FLINTGATE DR', 'SitusCity': 'DIAMOND BAR CA'}])
    monkeypatch.setattr(C.LA, '_get', lambda q: [])
    monkeypatch.setattr(C, 'archive_rows', lambda apn, documents=False: [])
    monkeypatch.setattr(D, 'resolve_address', lambda a: (FLINTGATE.read_text(), '8762034005'))
    monkeypatch.setattr(D.LA.A, '_get', lambda url, timeout=30:
        ("Property Not Found" if 'PropertyReview' in url else
         'Application Status PR20210001741 Application Status: Expired Issued Date: 12/02/2021').encode())
    r = C.lookup('20489 Flintgate Dr', 'diamondbar')
    assert r['solar_issued'] == '2021-12-02' and r['expired_solar']
    assert not r['solar_completed']
    assert r['permits'][0]['CityView parcel'] == '8762034005'
    assert r['permits'][0]['Parcel'] == '8762034028'
    assert r['permits'][0]['Excluded']
