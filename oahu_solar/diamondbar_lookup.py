"""Read public Diamond Bar CityView property permits and dated permit summaries."""
from __future__ import annotations
import html
import re
from datetime import datetime
from urllib.parse import quote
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


def lookup(apn, address):
    markup = LA.A._get(property_url(apn), timeout=30).decode('utf-8', 'replace')
    # Validate the returned property before accepting any permits.
    if not re.search(r'Parcel Number:\s*' + re.escape(apn) + r'\b', text(markup)):
        raise RuntimeError('CityView returned a different property')
    result = []
    for row in property_permits(markup):
        kind = LA.kind({'WORKCLASS_NAME': 'Complex' if row['work'] != 'Re-Roof' else '',
                        'DESCRIPTION': re.sub(r'\bSOLARIS\b', '', row['desc'], flags=re.I)})
        if not kind:
            continue
        url = BASE + '/Permit/StatusReference?referenceNumber=' + quote(row['reference'], safe='')
        permit = {'Permit': row['reference'], 'Address': address, 'Parcel': apn, 'Type': kind,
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
