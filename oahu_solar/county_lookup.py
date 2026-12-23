"""Live, exact-address EPIC-LA lookup, independent of the solar map snapshot."""
from __future__ import annotations
import re
from . import lacounty as LA

SUFFIXES = {'AVENUE': 'AVE', 'AV': 'AVE', 'STREET': 'ST', 'DRIVE': 'DR', 'ROAD': 'RD',
            'LANE': 'LN', 'COURT': 'CT', 'PLACE': 'PL', 'BOULEVARD': 'BLVD',
            'CIRCLE': 'CIR', 'TERRACE': 'TER'}


def street_address(value: str) -> str:
    value = re.split(r'\bROWLAND\s+HEIGHTS\b', value.upper())[0].split(',')[0]
    words = re.sub(r'[^A-Z0-9# -]', '', value).split()
    return ' '.join(SUFFIXES.get(w, w) for w in words)


def lookup(address: str) -> dict:
    street = street_address(address)
    if not re.fullmatch(r'\d+[A-Z]?\s+[A-Z][A-Z0-9 # -]*', street):
        raise ValueError('Enter a house number and street, such as 1724 Hollandale Ave.')
    if ',' in address and 'ROWLAND HEIGHTS' not in address.upper() and address.split(',', 1)[1].strip():
        raise ValueError('This lookup currently supports Rowland Heights addresses.')
    # Leading whitespace and abbreviated suffixes occur in county records. Query loosely,
    # then compare the entire normalized street address to avoid matching nearby homes.
    number, word = street.split()[:2]
    candidates = LA._get(f"upper(MAIN_ADDRESS) LIKE '%{number} %{word}%' AND "
                         "upper(MAIN_ADDRESS) LIKE '%ROWLAND HEIGHTS%'")
    matched = [f for f in candidates if street_address(f['attributes'].get('MAIN_ADDRESS') or '') == street]
    apns = sorted({str(f['attributes'].get('MAIN_AIN') or '').strip() for f in matched} - {''})
    records = list(matched)
    for apn in apns:
        safe = apn.replace("'", "''")
        records += LA._get(f"MAIN_AIN = '{safe}' AND MODULENAME = 'PermitManagement'")
    permits, seen = [], set()
    for f in records:
        a = f['attributes']
        if a.get('MODULENAME') != 'PermitManagement':
            continue
        key = a.get('CASENUMBER') or a.get('OBJECTID')
        if key in seen:
            continue
        seen.add(key)
        # SOLARIS shingles are a roofing product, not evidence of photovoltaic panels.
        cleaned = dict(a, DESCRIPTION=re.sub(r'\bSOLARIS\b', '', a.get('DESCRIPTION') or '', flags=re.I))
        kind = LA.kind(cleaned)
        if not kind:
            continue
        status = a.get('STATUS') or 'Unknown'
        permits.append({'Permit': a.get('CASENUMBER') or '', 'Address': (a.get('MAIN_ADDRESS') or '').strip(),
                        'Parcel': str(a.get('MAIN_AIN') or ''), 'Type': kind, 'Status': status,
                        'Applied': LA._date(a.get('APPLY_DATE')), 'Issued': LA._date(a.get('ISSUANCE_DATE')),
                        'Completed': LA._date(a.get('COMPLETE_DATE')),
                        'Description': a.get('DESCRIPTION') or '',
                        'Excluded': status.casefold() in {s.casefold() for s in LA.DEAD}})
    permits.sort(key=lambda p: p['Issued'] or p['Applied'])
    active = [p for p in permits if not p['Excluded']]
    solar = [p for p in active if p['Type'] in ('solar', 'solar+battery')]
    battery = [p for p in active if p['Type'] in ('battery', 'solar+battery')]
    return {'address': street, 'apns': apns, 'matched': bool(matched), 'permits': permits,
            'solar_issued': min((p['Issued'] for p in solar if p['Issued']), default=''),
            'solar_completed': min((p['Completed'] for p in solar if p['Completed'] and
                                    p['Status'].casefold() in ('finaled', 'complete', 'completed')), default=''),
            'battery': bool(battery), 'battery_same_permit': any(p['Type'] == 'solar+battery' for p in active)}
