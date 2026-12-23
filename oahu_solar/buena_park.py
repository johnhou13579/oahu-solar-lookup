"""Buena Park address lookup from city-issued monthly PDF reports.

Build only: pip install pypdf pdfplumber; python -m oahu_solar.buena_park MANIFEST.json
The app reads the shipped index and never treats payment dates as issue dates.
"""
from __future__ import annotations
import gzip
import json
import re
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import quote
from . import lacounty as LA
from . import county_lookup as C

REPORTS = 'https://www.buenapark.com/city_departments/community_development/building_division/monthly_issued_building_permits.php'
RECORDS = 'https://buenaparkpublicrecords.nextrequest.com/'
INDEX = Path(__file__).resolve().parent.parent / 'deploy/data/buena_park.json.gz'
PERMIT = re.compile(r'^[A-Z]{1,5}-?\d{2}-\d+\b', re.I)


def clean(value):
    return re.sub(r'\s+', ' ', value or '').strip()


def date(value):
    match = re.search(r'\b(\d{1,2}/\d{1,2}/(?:\d{4}|\d{2}))\b', value or '')
    if not match:
        return ''
    for fmt in ('%m/%d/%Y', '%m/%d/%y'):
        try:
            return datetime.strptime(match[1], fmt).strftime('%Y-%m-%d')
        except ValueError:
            pass
    return ''


def address_key(value):
    value = re.split(r',?\s*BUENA\s+PARK\b', clean(value), flags=re.I)[0]
    # Keep units. Street suffix is commonly omitted in the older city reports.
    value = value.replace(',', ' ')
    words = re.sub(r'[^A-Z0-9# /-]', '', value.upper()).split()
    words = [C.SUFFIXES.get(w, w) for w in words]
    if words and words[-1] in set(C.SUFFIXES.values()) | {'WAY', 'PKWY', 'TRL'}:
        words.pop()
    return ' '.join(words)


def classify(desc):
    desc = re.sub(r'\bSOLARIS\b', '', desc, flags=re.I)
    return LA.kind({'WORKCLASS_NAME': 'Simple', 'DESCRIPTION': desc}) or 'other'


def make_record(ref, address, desc, issued='', completed='', reported='', status='Not supplied', source='', page=1):
    if not PERMIT.match(ref) or not re.match(r'^\d+[A-Z]?\s+\S', address):
        return None
    return {'Permit': ref, 'Address': address, 'Type': classify(desc), 'Status': status,
            'Issued': issued, 'Completed': completed, 'Report date / payment date': reported,
            'Description': desc, 'Source URL': quote(source.split('?')[0], safe=':/%') + f'#page={page}'}


def parse_legacy(layout, source, page):
    lines = layout.splitlines()
    header = next((x for x in lines if re.search(r'Permit\s*#', x) and 'Project Descript' in x and 'Status' in x), None)
    if not header:
        return []
    a, d, s = (max(0, header.index(word)-4) for word in ('Address', 'Project Descript', 'Status'))
    starts = [i for i, line in enumerate(lines) if PERMIT.match(line.strip())]
    rows = []
    for n, start in enumerate(starts):
        block = lines[start:starts[n+1] if n+1 < len(starts) else len(lines)]
        # Stop before repeated headers or page footers.
        block = [line for line in block if not any(w in line for w in ('Permit #', 'Page ', 'Total Permits', 'Printed:'))]
        raw = '\n'.join(block)
        ref = PERMIT.match(lines[start].strip())[0]
        first = lines[start]
        columns = re.match(r'\s*[A-Z]{1,5}-?\d{2}-\d+\s+(\d+.*?)\s{2,}(\S)', first)
        row_a, row_d = (columns.start(1), columns.start(2)) if columns else (a, d)
        addr = clean(first[row_a:row_d])
        description_lines = []
        for line in block:
            marker = re.search(r'(?:Status|Issued Date|Finaled Date)\s*:', line)
            description_lines.append(line[row_d:marker.start() if marker else s])
        desc = clean(' '.join(description_lines))
        issued = re.search(r'Issued Date\s*:\s*(\d+/\d+/\d+)', raw)
        completed = re.search(r'Finaled Date\s*:\s*(\d+/\d+/\d+)', raw)
        status = re.search(r'Status\s*:\s*(\w+)', raw)
        row = make_record(ref, addr, desc, date(issued[1]) if issued else '',
                          date(completed[1]) if completed else '', status=status[1] if status else 'Not supplied',
                          source=source, page=page)
        if row:
            rows.append(row)
    return rows


def table_records(table, previous_header, source, page):
    out, header = [], previous_header
    for raw in table:
        row = [clean(v) for v in raw]
        if row:
            row[0] = re.sub(r'\s+', '', row[0]) if re.match(r'^[A-Z]+-?\d{2}-', row[0]) else row[0]
        lower = [v.lower() for v in row]
        if any(v in ('record #', 'permit #', 'permit number') for v in lower):
            header = lower
            continue
        if not header or len(row) != len(header) or not row or not PERMIT.match(row[0]):
            continue
        values = dict(zip(header, row))
        address = values.get('full address') or values.get('property address') or values.get('address', '')
        desc = values.get('work description') or values.get('project description') or ''
        # Do not pull owner or contractor columns into the searchable index.
        if not address:
            continue
        r = make_record(row[0], address, desc, date(values.get('date issued') or values.get('issued date')),
                        date(values.get('date finaled') or values.get('finaled date')),
                        date(values.get('date paid') or values.get('date/time')),
                        values.get('status', 'As reported; current status unknown'), source, page)
        if r:
            r['Record category'] = values.get('record type') or values.get('permit type', '')
            out.append(r)
    return out, header


def parse_pdf(item):
    if 'error' in item:
        return [], {'url': item['url'], 'error': item['error']}
    from pypdf import PdfReader
    import pdfplumber
    rows, skipped = [], []
    try:
        reader = PdfReader(item['path'])
        modern = None
        header = None
        for i, p in enumerate(reader.pages):
            text = p.extract_text() or ''
            if 'Project Descript' in text and 'Issued Date' in text:
                if p.rotation:
                    if modern is None:
                        modern = pdfplumber.open(item['path'])
                    layout = modern.pages[i].extract_text(layout=True) or ''
                    modern.pages[i].close()
                else:
                    layout = p.extract_text(extraction_mode='layout') or ''
                found = parse_legacy(layout, item['url'], i+1)
            else:
                if modern is None:
                    modern = pdfplumber.open(item['path'])
                found = []
                for table in modern.pages[i].extract_tables():
                    batch, header = table_records(table, header, item['url'], i+1)
                    found.extend(batch)
                modern.pages[i].close()
            rows.extend(found)
            expected = len(set(re.findall(r'\b[A-Z]{1,5}-?\d{2}-\d{2,}\b', text)))
            if len({r['Permit'] for r in found}) < expected or not text.strip():
                skipped.append(i+1)
        if modern:
            modern.close()
        return rows, {'url': item['url'], 'pages': len(reader.pages), 'records': len(rows), 'unparsed_pages': skipped}
    except Exception as exc:
        return [], {'url': item['url'], 'error': str(exc)}


def build(manifest):
    from concurrent.futures import ProcessPoolExecutor
    items = json.loads(Path(manifest).read_text())
    rows, sources = [], []
    with ProcessPoolExecutor(max_workers=4) as pool:
        for batch, source in pool.map(parse_pdf, items):
            rows.extend(batch); sources.append(source)
            if len(sources) % 10 == 0:
                print(f'Parsed {len(sources)}/{len(items)} reports; {len(rows)} rows', flush=True)
    unique = {}
    for row in rows:
        key = (row['Permit'], address_key(row['Address']), row['Description'], row['Issued'], row['Completed'])
        unique.setdefault(key, row)
    data = {'built': datetime.now(timezone.utc).date().isoformat(), 'reports': sources, 'records': list(unique.values())}
    INDEX.parent.mkdir(parents=True, exist_ok=True)
    with gzip.open(INDEX, 'wt') as f:
        json.dump(data, f)
    print('Saved', INDEX, 'records', len(unique), 'errors', sum('error' in s for s in sources), flush=True)


def lookup(address):
    key = address_key(address)
    if not re.fullmatch(r'\d+[A-Z]?\s+[A-Z][A-Z0-9 #/-]*', key):
        raise ValueError('Enter a house number and street in Buena Park.')
    with gzip.open(INDEX, 'rt') as f:
        data = json.load(f)
    rows = [r for r in data['records'] if address_key(r['Address']) == key]
    eligible = [r for r in rows if not re.search(r'Void|Cancel|Withdraw|Deni|Reject|Revok', r['Status'], re.I)]
    solar = [r for r in eligible if r['Type'] in ('solar', 'solar+battery')]
    battery = [r for r in eligible if r['Type'] in ('battery', 'solar+battery')]
    return {'address': key, 'records': sorted(rows, key=lambda r: r['Issued'] or r['Report date / payment date']),
            'solar_issued': min((r['Issued'] for r in solar if r['Issued']), default=''),
            'solar_completed': max((r['Completed'] for r in solar if r['Completed']), default=''),
            'battery': bool(battery), 'built': data['built'], 'reports': data['reports']}


if __name__ == '__main__':
    import sys
    build(sys.argv[1])
