"""Read public Diamond Bar CityView property permits and dated permit summaries."""
from __future__ import annotations
import html
import json
import http.cookiejar
import urllib.request
import re
from datetime import datetime
from urllib.parse import quote, urlencode, urlparse, parse_qs
from . import lacounty as LA

BASE = 'https://cvweb.diamondbarca.gov'


def property_url(apn):
    return BASE + '/Property/PropertyReview?searchKey=code&searchValue=PRO' + quote(apn, safe='')


def text(markup):
    return re.sub(r'\s+', ' ', html.unescape(re.sub(r'<[^>]+>', ' ', markup))).strip()


def date(value):
    try:
        return datetime.strptime(value, '%m/%d/%Y').strftime('%Y-%m-%d')
    except (ValueError, TypeError):
        return ''


def property_permits(markup):
    table = re.search(r'<table\b[^>]*id=["\']propertyPermits["\'][^>]*>(.*?)</table>', markup, re.S | re.I)
    if not table:
        raise RuntimeError('CityView permit table unavailable')
    rows, current = [], None
    for attrs, body in re.findall(r'<tr\b([^>]*)>(.*?)</tr>', table[1], re.S | re.I):
        if 'cv-tr-top' in attrs:
            cells = re.findall(r'<td\b[^>]*>(.*?)</td>', body, re.S | re.I)
            if len(cells) != 5:
                raise RuntimeError('CityView permit format changed')
            ref, category, work, status, issued = map(text, cells)
            current = dict(reference=ref, category=category, work=work, status=status, issued=date(issued), desc='')
            rows.append(current)
        elif 'cv-tr-details' in attrs and current:
            desc = re.search(r'<label\b[^>]*>\s*Description\s*</label>\s*:\s*<span\b[^>]*>(.*?)</span>', body, re.S | re.I)
            if desc:
                current['desc'] = text(desc[1])
    return rows


def summary_dates(markup, reference):
    plain = text(markup)
    if reference not in plain or 'Application Status' not in plain:
        raise RuntimeError('CityView permit summary unavailable')
    out = {}
    for key, label in [('Applied', 'Application Date'), ('Issued', 'Issued Date'), ('Completed', 'Date Finalled')]:
        match = re.search(r'\b' + label + r'\s*:\s*(\d{2}/\d{2}/\d{4})', plain)
        out[key] = date(match[1]) if match else ''
    return out


def address_matches(markup, address):
    from .county_lookup import street_address
    table = re.search(r'<table\b[^>]*id=["\']propertyAddresses["\'][^>]*>(.*?)</table>', markup, re.S | re.I)
    if not table:
        return False
    for row in re.findall(r'<tr\b[^>]*>(.*?)</tr>', table[1], re.S | re.I):
        cells = {name: text(value) for name, value in re.findall(
            r'<td\b[^>]*class=["\']([^"\']+)["\'][^>]*>(.*?)</td>', row, re.S | re.I)}
        candidate = ' '.join(cells.get(k, '') for k in ('tableStreetNumber', 'tablePreStreetDirection',
                            'tableStreetName', 'tableStreetDirection', 'tableUnitNumber'))
        if street_address(candidate) == street_address(address):
            return True
    return False


def resolve_address(address):
    # CityView's address search requires its normal anonymous session cookie.
    opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
    opener.open(BASE + '/Property/Locate', timeout=30).read()
    response = opener.open(BASE + '/Property/LocateResults?' + urlencode(
        {'locationDesc': address, 'baddmaplocation': ''}), timeout=30)
    redirect = json.loads(response.read()).get('RedirectUrl') or ''
    target = urlparse(redirect)
    if target.scheme or target.netloc or target.path != '/Property/PropertyReview':
        raise RuntimeError('CityView address search did not identify a unique property')
    code = parse_qs(target.query).get('searchValue', [''])[0]
    if not re.fullmatch(r'PRO\d+', code):
        raise RuntimeError('Invalid CityView property identifier')
    markup = opener.open(BASE + redirect, timeout=30).read().decode('utf-8', 'replace')
    if not address_matches(markup, address):
        raise RuntimeError('CityView address search returned a different address')
    return markup, code[3:]


def lookup(apn, address):
    markup = LA.A._get(property_url(apn), timeout=30).decode('utf-8', 'replace')
    portal_apn = apn
    # Some CityView parcels use a different identifier from the current assessor record.
    if 'Property Not Found' in text(markup):
        markup, portal_apn = resolve_address(address)
    # Validate the returned property before accepting any permits.
    if not re.search(r'Parcel Number:\s*' + re.escape(portal_apn) + r'\b', text(markup)):
        raise RuntimeError('CityView returned a different property')
    result = []
    for row in property_permits(markup):
        kind = LA.kind({'WORKCLASS_NAME': 'Complex' if row['work'] != 'Re-Roof' else '',
                        'DESCRIPTION': re.sub(r'\bSOLARIS\b', '', row['desc'], flags=re.I)})
        if not kind:
            continue
        url = BASE + '/Permit/StatusReference?referenceNumber=' + quote(row['reference'], safe='')
        permit = {'Permit': row['reference'], 'Address': address, 'Parcel': apn, 'CityView parcel': portal_apn, 'Property URL': property_url(portal_apn), 'Type': kind,
                  'Status': row['status'], 'Applied': '', 'Issued': row['issued'], 'Completed': '',
                  'Description': row['desc'], 'Source': 'Diamond Bar CityView', 'Source URL': url,
                  'Excluded': bool(LA.CV_DEAD.search(row['status']))}
        try:
            dates = summary_dates(LA.A._get(url, timeout=30).decode('utf-8', 'replace'), row['reference'])
            permit.update({k: v for k, v in dates.items() if v})
        except Exception:
            permit['Detail warning'] = 'Permit summary unavailable; dates may be incomplete.'
        result.append(permit)
    return result
