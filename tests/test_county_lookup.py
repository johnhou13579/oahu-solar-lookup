from oahu_solar import county_lookup as C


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
