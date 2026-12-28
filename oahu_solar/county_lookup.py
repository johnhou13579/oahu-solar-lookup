"""Live parcel-based lookup across EPIC-LA and the county historical permit viewer."""
from __future__ import annotations
import re
import json
import urllib.parse
from datetime import datetime
from . import lacounty as LA
from . import diamondbar_lookup as DB
from . import walnut_reports as WR

LOOKUP_AREAS = {'rowland': ('Rowland Heights', '91748'), 'walnut': ('Walnut', '91789'), 'diamondbar': ('Diamond Bar', '91765'),
                'westcovina': ('West Covina', '91790')}
ZIPS = {'diamondbar': ('91765', '91789'), 'westcovina': ('91790', '91791', '91792', '91793')}
WEST_COVINA_BUILDING = 'https://www.westcovina.gov/228/Building-Division'
WEST_COVINA_RECORDS = 'https://www.westcovina.gov/183/Public-Records-Act-Requests'
WALNUT_BUILDING = 'https://www.walnutca.gov/For-Residents/Departments/Community-Development/Building-Safety-Division'

SUFFIXES = {'AVENUE': 'AVE', 'AV': 'AVE', 'STREET': 'ST', 'DRIVE': 'DR', 'ROAD': 'RD',
            'LANE': 'LN', 'COURT': 'CT', 'PLACE': 'PL', 'BOULEVARD': 'BLVD',
            'CIRCLE': 'CIR', 'TERRACE': 'TER'}


def street_address(value: str) -> str:
    value = value.upper().split(',')[0]
    value = re.sub(r'\s+(?:ROWLAND\s+HEIGHTS|WALNUT|DIAMOND\s+BAR|WEST\s+COVINA)(?:\s+CA(?:LIFORNIA)?)?(?:\s+\d{5}(?:-\d{4})?)?\s*$', '', value)
    words = re.sub(r'[^A-Z0-9# -]', '', value).split()
    return ' '.join(SUFFIXES.get(w, w) for w in words)


def search_terms(street: str) -> tuple[str, str]:
    """County street fields omit directions, which are still kept in exact matching."""
    words = street.split()
    names = words[1:]
    if names and names[0] in {'N', 'S', 'E', 'W', 'NE', 'NW', 'SE', 'SW',
                             'NORTH', 'SOUTH', 'EAST', 'WEST'}:
        names = names[1:]
    if not names:
        raise ValueError('Enter the street name after the direction.')
    return words[0], names[0]


class AmbiguousAddress(ValueError):
    """Several county addresses could match a suffix correction."""


def _without_suffix(address: str) -> str:
    words = street_address(address).split()
    if words and words[-1] in set(SUFFIXES.values()) | {'WAY', 'PLAZA', 'PKWY', 'TRL'}:
        words.pop()
    return ' '.join(words)


def _split_direction(address: str) -> tuple[str, str]:
    """('502 FRANKFURT AVE', 'S') for '502 S Frankfurt Ave'."""
    words = street_address(address).split()
    if len(words) > 2 and words[1] in {'N', 'S', 'E', 'W', 'NORTH', 'SOUTH', 'EAST', 'WEST'}:
        return ' '.join(words[:1] + words[2:]), words[1][0]
    return ' '.join(words), ''


def _same_but_direction(a: str, b: str) -> bool:
    """One side left the N/S/E/W out. Two different directions are two different homes."""
    (a, da), (b, db) = _split_direction(a), _split_direction(b)
    return a == b and (not da or not db or da == db)


def match_addresses(rows: list[dict], street: str, address_of) -> list[dict]:
    """Prefer exact matches. Correct only a unique suffix or N/S/E/W variant of the full street name."""
    exact = [r for r in rows if street_address(address_of(r) or '') == street]
    if exact:
        return exact
    nearby = [r for r in rows if _without_suffix(address_of(r) or '') == _without_suffix(street)]
    nearby = nearby or [r for r in rows if _same_but_direction(address_of(r) or '', street)]
    addresses = {street_address(address_of(r)) for r in nearby}
    if len(addresses) > 1:
        raise AmbiguousAddress('More than one county address matches. Enter the exact address: ' +
                               '; '.join(sorted(addresses)))
    return nearby


PARCEL_QUERY = "https://dpw.gis.lacounty.gov/dpw/rest/services/GIS_Web_Services/MapServer/2/query"
ARCHIVE = ("https://apps.gis.lacounty.gov/Geocortex/Essentials/GISVIEWER/REST/sites/LA_County_BPV/"
           "map/mapservices/6/layers/0/datalinks/")
EPIC_SITE = 'https://losangelescountyca-energovweb.tylerhost.net/apps/selfservice'
HISTORY_VIEWER = "https://apps.gis.lacounty.gov/dpw/m/?viewer=bpv_wf5&AIN="


def _json(url: str, params: dict) -> dict:
    data = json.loads(LA.A._get(url + '?' + urllib.parse.urlencode({**params, 'f': 'json'}), timeout=30))
    if 'error' in data:
        raise RuntimeError('County source returned an error')
    return data


def find_parcels(street: str, area: str = 'rowland') -> list[dict]:
    number, word = search_terms(street)
    zips = ZIPS.get(area, LOOKUP_AREAS[area][1:])
    zip_filter = '(' + ' OR '.join(f"SitusZIP LIKE '{z}%'" for z in zips) + ')'
    data = _json(PARCEL_QUERY, {
        'where': f"SitusHouseNo = '{number}' AND upper(SitusStreet) LIKE '%{word}%' AND {zip_filter}",
        'outFields': 'AIN,SitusAddress,SitusCity,SitusZIP,TaxRateCity', 'returnGeometry': 'false'})
    if 'features' not in data:
        raise RuntimeError('Invalid parcel response')
    return match_addresses([f['attributes'] for f in data['features']], street,
                           lambda r: r.get('SitusAddress'))


def archive_rows(apn: str, documents: bool = False) -> list[dict]:
    source = 'GISP_Dapts_Webservice' if documents else 'GISP_Dapts'
    data = _json(ARCHIVE + source + '/link', {'pff_AIN': apn})
    if 'results' not in data:
        raise RuntimeError('Invalid historical permit response')
    rows = []
    for result in data['results']:
        linked = result['linkedData']
        rows.extend(dict(zip(linked['columns'], r['row'])) for r in linked['rows'])
    return rows


def _historical_date(value: str) -> str:
    if not value or not value.strip():
        return ''
    try:
        return datetime.strptime(value.strip(), '%Y/%m/%d').strftime('%Y-%m-%d')
    except ValueError:
        return ''


def historical_permit(row: dict, apn: str) -> dict | None:
    desc = (row.get('Work Description') or '').strip()
    cleaned = re.sub(r'\bSOLARIS\b', '', desc, flags=re.I)
    kind = LA.kind({'WORKCLASS_NAME': 'Simple', 'DESCRIPTION': cleaned})
    if not kind:
        return None
    status = (row.get('App Status') or 'Unknown').strip()
    disposition = (row.get('App Disposition') or '').strip()
    link = (row.get('Permit Link') or '').strip()
    # The county still hands out its old site's address, which now drops you on the home page. Same ID, new site.
    match = re.match(r'https://epicla\.lacounty\.gov/.*#/permit/([0-9a-f-]{36})$', link, re.I)
    link, direct = (EPIC_SITE + '#/permit/' + match[1], True) if match else ('', False)
    return {'Permit': (row.get('Permit ID') or '').strip(), 'Address': (row.get('Permit Address') or '').strip(),
            'Parcel': apn, 'Type': kind, 'Status': status, 'Disposition': disposition,
            'Applied': _historical_date(row.get('Date App Init')),
            'Issued': _historical_date(row.get('Date Permit Issued')),
            'Completed': _historical_date(row.get('Date Permit Finalized')),
            'Description': desc, 'Source': 'Historical Permit Viewer',
            'Source URL': link if direct else HISTORY_VIEWER + apn, 'Direct link': direct,
            'Excluded': any(v.casefold() in {x.casefold() for x in LA.DEAD} for v in (status, disposition))}


def walnut_permit(row: dict) -> dict:
    """A City of Walnut report row in the same shape as a county permit."""
    label = {'solar_plan_check': 'solar plan check only', 'solar_other': 'solar revision / fee',
             'electrical': 'electrical (work not described)'}.get(row['kind'], row['kind'])
    return {'Permit': row['permit'], 'Address': row['address'], 'Parcel': '', 'Type': label,
            'Status': 'Listed in city report', 'Applied': '', 'Issued': row['date'], 'Completed': '',
            'Description': row['type'], 'Source': f"City of Walnut · {row['report']} · row {row['row']}",
            'Source URL': '', 'Excluded': False, 'Report': row['report'], 'Report row': row['row']}


def lookup(address: str, area: str = 'rowland') -> dict:
    if area not in LOOKUP_AREAS:
        raise ValueError('Choose ' + ', '.join(v[0] for v in LOOKUP_AREAS.values()) + '.')
    city, zipcode = LOOKUP_AREAS[area]
    street = street_address(address)
    if not re.fullmatch(r'\d+[A-Z]?\s+[A-Z][A-Z0-9 # -]*', street):
        raise ValueError('Enter a house number and street, such as 1724 Hollandale Ave.')
    if ',' in address and city.upper() not in address.upper() and address.split(',', 1)[1].strip():
        raise ValueError(f'Choose the matching area, or enter a {city} address.')
    # Leading whitespace and abbreviated suffixes occur in county records. Query loosely,
    # then compare the entire normalized street address to avoid matching nearby homes.
    number, word = search_terms(street)
    requested_street = street
    warnings, sources, documents = [], [], []
    def attempt(label, action):
        try:
            rows = action()
            sources.append({'Source': label, 'Status': 'Checked', 'Records': len(rows)})
            return rows
        except AmbiguousAddress:
            raise
        except Exception:
            warnings.append(f"{label} could not be checked. Results are incomplete; try again.")
            sources.append({'Source': label, 'Status': 'Unavailable', 'Records': None})
            return []

    parcels = attempt('LA County parcel identification', lambda: find_parcels(street, area))
    if parcels and parcels[0].get('SitusAddress'):
        street = street_address(parcels[0]['SitusAddress'])
    candidates = attempt('EPIC-LA address search', lambda: LA._get(
        f"upper(MAIN_ADDRESS) LIKE '%{number} %' AND upper(MAIN_ADDRESS) LIKE '%{word}%' AND "
        f"(upper(MAIN_ADDRESS) LIKE '%, {city.upper()} CA%' OR "
        + ' OR '.join(f"upper(MAIN_ADDRESS) LIKE '%{z}%'" for z in ZIPS.get(area, (zipcode,))) + ')'))
    if parcels:
        matched = [f for f in candidates if street_address(f['attributes'].get('MAIN_ADDRESS') or '') == street]
    else:
        matched = match_addresses(candidates, street, lambda f: f['attributes'].get('MAIN_ADDRESS'))
        if matched:
            street = street_address(matched[0]['attributes']['MAIN_ADDRESS'])
    apns = sorted({str(f['attributes'].get('MAIN_AIN') or '').strip() for f in matched}
                  | {str(p['AIN']).strip() for p in parcels})
    apns = [apn for apn in apns if apn]
    records, historical = list(matched), []
    cityview_parcels = {str(p['AIN']).strip() for p in parcels
                        if 'DIAMOND BAR' in (p.get('SitusCity') or '').upper()}
    if area == 'diamondbar':
        cityview_parcels.update(apns)
    for apn in apns:
        safe = apn.replace("'", "''")
        records += attempt(f'EPIC-LA parcel {apn}', lambda: LA._get(
            f"MAIN_AIN = '{safe}' AND MODULENAME = 'PermitManagement'"))
        if apn in cityview_parcels:
            historical.extend(attempt(f'Diamond Bar CityView · {apn}', lambda: DB.lookup(apn, street)))
        rows = attempt(f'Historical permits · {apn}', lambda: archive_rows(apn))
        historical.extend(p for row in rows if (p := historical_permit(row, apn)))
        scans = attempt(f'Scanned documents · {apn}', lambda: archive_rows(apn, documents=True))
        for scan in scans:
            url = scan.get('File Link') or ''
            if urllib.parse.urlparse(url).hostname == 'pwbsdnas.blob.core.windows.net' and url.startswith('https://'):
                documents.append({'File': scan.get('File Name') or 'Scanned permit', 'URL': url, 'Parcel': apn})
    if not apns:
        sources.append({'Source': 'Historical permits and scans', 'Status': 'Not checked — parcel not identified', 'Records': None})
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
                        'Description': a.get('DESCRIPTION') or '', 'Source': 'EPIC-LA',
                        'Source URL': EPIC_SITE + '#/search?m=2&fm=1&ps=10&pn=1&em=true&st=' + urllib.parse.quote(str(key)),
                        'Excluded': status.casefold() in {s.casefold() for s in LA.DEAD}})
    # The historical viewer also mirrors some newer EPIC records. Count each permit once.
    by_permit = {(p['Parcel'], p['Permit'].strip().upper()): p for p in permits}
    for old in historical:
        key = (old['Parcel'], old['Permit'].strip().upper())
        existing = by_permit.get(key) if old['Permit'] else None
        if existing:
            existing['Source'] = '; '.join(dict.fromkeys([existing['Source'], old['Source']]))
            existing['Historical source URL'] = old['Source URL']
            if old.get('Direct link'):
                existing['Source URL'] = old['Source URL']
        else:
            permits.append(old)
            by_permit[key] = old
    city_rows = []
    if area == 'walnut':
        city_rows = attempt('City of Walnut monthly reports', lambda: WR.lookup(street))
        permits += [walnut_permit(r) for r in city_rows if r['kind'] != 'other']
    limits = {(p.get('TaxRateCity') or '').strip().upper() for p in parcels} - {''}
    in_city = (city.upper() in limits) if limits else None
    permits.sort(key=lambda p: p['Issued'] or p['Applied'])
    active = [p for p in permits if not p['Excluded']]
    solar = [p for p in active if p['Type'] in ('solar', 'solar+battery')]
    issued_solar = solar + [p for p in permits if p['Type'] in ('solar', 'solar+battery')
                            and p['Status'].casefold() == 'expired' and p['Issued']]
    battery = [p for p in active if p['Type'] in ('battery', 'solar+battery')]
    return {'area': area, 'city': 'Diamond Bar' if cityview_parcels else city, 'address': street, 'requested_address': requested_street, 'apns': apns, 'matched': bool(matched or parcels or city_rows), 'in_city': in_city, 'city_rows': city_rows,
            'pv_seen': bool(issued_solar) or any(p['Type'] == 'solar_seen' for p in active),
            'battery_issued': min((p['Issued'] for p in battery if p['Issued']), default=''), 'permits': permits,
            'sources': sources, 'warnings': warnings + [p['Detail warning'] for p in permits if p.get('Detail warning')], 'documents': documents,
            'solar_issued': min((p['Issued'] for p in issued_solar if p['Issued']), default=''),
            'expired_solar': any(p['Status'].casefold() == 'expired' for p in issued_solar),
            'solar_completed': min((p['Completed'] for p in solar if p['Completed'] and
                                    p['Status'].casefold() in ('finaled', 'finalled', 'finalized', 'complete', 'completed')), default=''),
            'battery': bool(battery), 'battery_same_permit': any(p['Type'] == 'solar+battery' for p in active)}
