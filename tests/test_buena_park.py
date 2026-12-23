import gzip
import json
from pathlib import Path
from oahu_solar import buena_park as B


def test_legacy_azalea_issue_not_installation_date():
    layout = (Path(__file__).parent / 'fixtures/buena_park_azalea_2016.txt').read_text()
    rows = B.parse_legacy(layout, 'https://www.buenapark.com/JUNE2016.pdf', 18)
    assert len(rows) == 1
    r = rows[0]
    assert r['Permit'] == 'B16-1148' and r['Address'] == '7943 AZALEA'
    assert r['Issued'] == '2016-06-06' and not r['Completed']
    assert '3.060 KW' in r['Description'] and '12 MICRO INVERTERS' in r['Description']
    assert 'Issued' not in r['Description']


def test_payment_date_is_never_issue_date_and_headers_carry_over():
    header = ['Record #', 'Full Address', 'Date Paid', 'Work Description']
    rows, carried = B.table_records([header, ['S-26-1', '123 TEST DR, BUENA PARK, CA 90620',
                                 '10/22/2026 10:14', 'INSTALL PV WITH ESS']], None, 'https://example.com/a.pdf', 1)
    assert rows[0]['Report date / payment date'] == '2026-10-22'
    assert not rows[0]['Issued'] and rows[0]['Type'] == 'solar+battery'
    next_rows, _ = B.table_records([['S-26-2', '124 TEST DR', '', 'INSTALL PV WITHOUT ESS']], carried,
                                  'https://example.com/a.pdf', 2)
    assert next_rows[0]['Type'] == 'solar'


def test_explicit_issue_column_is_preserved():
    rows, _ = B.table_records([['Record #', 'Full Address', 'Date Issued', 'Work Description'],
                              ['S-26-3', '123 TEST DR', '10/23/2026', 'PV system']], None, '', 1)
    assert rows[0]['Issued'] == '2026-10-23'


def test_address_formats_and_unit_separation():
    assert B.address_key('7943 Azalea Dr Buena Park, CA 90620-1919') == B.address_key('7943 AZALEA')
    assert B.address_key('7943 Azalea Drive, Buena Park, CA 90620') == '7943 AZALEA'
    assert B.address_key('7943 Azalea Dr, Unit 2, Buena Park, CA 90620') != '7943 AZALEA'
    assert B.address_key('7943 Azalea Dr Unit 1/2') != B.address_key('7943 Azalea Dr Unit 12')


def test_lookup_does_not_mix_neighbors_or_cancelled_batteries(tmp_path, monkeypatch):
    path = tmp_path / 'index.gz'
    rows = [B.make_record('B16-1148', '7943 AZALEA', 'INSTALL 12 SOLAR PANELS', '2016-06-06'),
            B.make_record('S-26-1', '7943 AZALEA DR', 'INSTALL ESS', status='Cancelled'),
            B.make_record('S-26-2', '7944 AZALEA DR', 'INSTALL ESS')]
    with gzip.open(path, 'wt') as f:
        json.dump({'built': '2026-12-23', 'reports': [], 'records': rows}, f)
    monkeypatch.setattr(B, 'INDEX', path)
    r = B.lookup('7943 Azalea Dr Buena Park, CA 90620-1919')
    assert r['solar_issued'] == '2016-06-06' and not r['battery']
    assert len(r['records']) == 2
