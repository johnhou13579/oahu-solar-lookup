import gzip
import json
import pytest
from oahu_solar import county_lookup as C, walnut_reports as W
from oahu_solar.ui.arcadia_page import _summary

HEAD = ['PERMIT #', 'CR #', 'DATE', 'PERMIT TYPE', 'ADDRESS', 'VALUATION', 3270.0]
PARCELS = {'20258': [('SAN GABRIEL VALLEY', 'DR')], '123': [('OAK', 'CT'), ('OAK', 'DR')],
           '933': [('CHAPARRAL', 'DR'), ('LEMON', 'AVE')], '775': [('BRIDLE TRAIL', 'RD')]}


def test_only_issued_solar_counts():
    for t in ('SOLAR', 'P\\C & SOLAR', 'P\\C &SOLAR', 'P/C AND SOLAR', 'P\\C 7 SOLAR'):
        assert W.kind(t) == 'solar', t
    for t in ('P\\C SOLAR', 'P\\CSOLAR', 'P/C SOLAR', '[\\C SOLAR', 'SOLAR P\\C'):
        assert W.kind(t) == 'solar_plan_check', t
    assert W.kind('SOLAR REV') == 'solar_other' and W.kind('REINST SOLAR') == 'solar_seen'
    assert W.kind('SOLID PATIO') == 'other' and W.kind('ELECTRICAL') == 'electrical'


def test_dates_fall_back_to_the_report_month():
    assert W.permit_date(46268.0, '2026-09') == '2026-09-03'
    assert W.permit_date('29-AU G-19', '2019-08') == '2019-08-29'
    assert W.permit_date('112-DEC-16', '2016-12') == '2016-12'
    assert W.permit_date('', '2020-06') == '2020-06'
    assert W.permit_date(43000.0, '2026-09') == '2026-09'     # years away: a typo


def test_sheet_with_leading_blank_column_keeps_excel_row():
    rows = [[''], ['', *HEAD], ['', '27281-83', '50-34234', 42464.0, 'SOLAR', '695 TUOLUMNE', 7100.0, .9]]
    r, = W.parse_sheet(rows, 'BUILD REPORT APRIL 2016.xls')
    assert (r['permit'], r['date'], r['address'], r['row']) == ('27281-83', '2016-04-04', '695 TUOLUMNE', 3)


def test_addresses_match_parcels_without_guessing():
    assert W.canonical('20258 SAN GABIREL VAL', PARCELS) == ('20258 SAN GABRIEL VALLEY DR', 'spelling')
    assert W.canonical('933 CHARRAL DR', PARCELS)[0] == '933 CHAPARRAL DR'
    assert W.canonical('775 BRIDLE TRAIL', PARCELS)[0] == '775 BRIDLE TRAIL RD'
    assert W.canonical('123 OAK', PARCELS) == ('', 'none')       # Ct or Dr? unknown
    assert W.canonical('123 OAK CT', PARCELS) == ('123 OAK CT', 'exact')
    assert W.canonical('933 WILLOW', PARCELS) == ('', 'none')


@pytest.fixture
def index(tmp_path, monkeypatch):
    def row(address, t, day, n, county=''):
        return {'permit': str(n), 'receipt': '', 'date': day, 'type': t, 'address': address, 'valuation': '',
                'report': 'R 2022.xls', 'row': n, 'county_address': county, 'match': 'exact'}
    rows = [row('123 OAK CT', 'P\\C SOLAR', '2022-01-02', 3, '123 OAK CT'),
            row('123 OAK CT', 'SOLAR', '2022-02-03', 4, '123 OAK CT'),
            row('123 OAK DR', 'SOLAR', '2019-02-03', 5, '123 OAK DR'),
            row('124 OAK CT', 'P\\C SOLAR', '2022-01-02', 6, '124 OAK CT')]
    path = tmp_path / 'w.gz'
    path.write_bytes(gzip.compress(json.dumps({'built': '', 'reports': [], 'records': rows}).encode()))
    monkeypatch.setattr(W, 'INDEX', path)
    W._load.cache_clear()
    monkeypatch.setattr(C.LA, '_get', lambda q: [])
    monkeypatch.setattr(C, 'archive_rows', lambda apn, documents=False: [])
    monkeypatch.setattr(C, 'find_parcels', lambda street, area='rowland': [
        {'AIN': '1', 'SitusAddress': street, 'TaxRateCity': city[0]}])
    city = ['WALNUT']
    yield city
    W._load.cache_clear()


def test_lookup_keeps_same_named_streets_apart_and_battery_unknown(index):
    r = C.lookup('123 Oak Court, Walnut, CA 91789', 'walnut')
    assert [x['row'] for x in r['city_rows']] == [3, 4]
    assert r['solar_issued'] == '2022-02-03' and not r['battery']
    assert _summary(r) == ('Yes · 2022', 'Not known')


def test_plan_check_alone_is_not_pv(index):
    assert _summary(C.lookup('124 Oak Ct', 'walnut')) == ('None since Mar 2016', 'Not known')


def test_west_covina_city_home_is_not_known_but_county_home_is(index):
    index[0] = 'WEST COVINA'
    assert _summary(C.lookup('2745 E Miranda St, West Covina, CA 91792', 'westcovina')) == ('Not known', 'Not known')
    index[0] = 'unincorporated'
    assert _summary(C.lookup('2745 E Miranda St', 'westcovina')) == ('No permit found', 'No permit found')


def test_direction_left_out_matches_only_one_home():
    rows = [{'a': '502 S FRANKFURT AVE'}]
    match = lambda rows, s: C.match_addresses(rows, C.street_address(s), lambda r: r['a'])
    assert match(rows, '502 Frankfurt Ave') == rows
    assert not match(rows, '502 N Frankfurt Ave')
    with pytest.raises(C.AmbiguousAddress):
        match(rows + [{'a': '502 N FRANKFURT AVE'}], '502 Frankfurt Ave')


def test_county_permit_link_points_at_the_current_site():
    ident = 'd09899fe-0317-41bb-85ed-71b673cebb6f'
    row = {'Permit ID': 'P', 'Work Description': 'ROOF MOUNT SOLAR PV',
           'Permit Link': 'https://epicla.lacounty.gov/energov_prod/SelfService/#/permit/' + ident}
    assert C.historical_permit(row, '1')['Source URL'] == C.EPIC_SITE + '#/permit/' + ident
    row['Permit Link'] = 'https://example.com/#/permit/' + ident
    assert C.historical_permit(row, '1')['Source URL'] == C.HISTORY_VIEWER + '1'
