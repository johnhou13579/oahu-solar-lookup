"""City of Walnut monthly building reports (Excel, March 2016 on), indexed by property address.

Build only: pip install -r scripts/requirements-permit-reports.txt
            python -m oahu_solar.walnut_reports "/path/to/Build Reports Mar 2016 to Oct 2026"

The reports give a permit type ("SOLAR", "ELECTRICAL") and no job description, so they can date PV but never say
whether there is a battery. Report addresses are hand-typed; the build matches them to county parcel addresses.
"""
from __future__ import annotations
import gzip
import json
import re
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta, timezone
from difflib import SequenceMatcher
from functools import lru_cache
from pathlib import Path

INDEX = Path(__file__).resolve().parent.parent / 'deploy/data/walnut_reports.json.gz'
MONTHS = ('JANUARY', 'FEBRUARY', 'MARCH', 'APRIL', 'MAY', 'JUNE', 'JULY', 'AUGUST', 'SEPTEMBER', 'OCTOBER',
          'NOVEMBER', 'DECEMBER')
SUFFIX = {'AVENUE': 'AVE', 'AV': 'AVE', 'STREET': 'ST', 'DRIVE': 'DR', 'ROAD': 'RD', 'LANE': 'LN', 'COURT': 'CT',
          'PLACE': 'PL', 'BOULEVARD': 'BLVD', 'BL': 'BLVD', 'BLV': 'BLVD', 'CIRCLE': 'CIR', 'CR': 'CIR', 'CRCL': 'CIR',
          'WY': 'WAY', 'PARKWAY': 'PKWY'}
SUFFIXES = set(SUFFIX.values())
# Trail and Terrace are part of the name here ("Bridle Trail Rd", "Highland Terrace"), not droppable suffixes
WORDS = {'TRL': 'TRAIL', 'TR': 'TRAIL', 'TER': 'TERRACE', 'TERR': 'TERRACE', 'MT': 'MOUNTAIN', 'BEND': 'BND',
         'CYN': 'CANYON', 'CAM': 'CAMINO', 'MTN': 'MOUNTAIN', 'VLY': 'VALLEY', 'SPGS': 'SPRINGS', 'HTS': 'HEIGHTS'}
DIRECTIONS = {'N', 'S', 'E', 'W', 'NORTH', 'SOUTH', 'EAST', 'WEST'}


def parse_address(value: str) -> tuple[str, str, str] | None:
    """'19829 E. Skyline Dr' -> ('19829', 'SKYLINE', 'DR'). Suffix is '' when the report leaves it out."""
    value = re.sub(r"[^A-Z0-9# -]", '', re.sub(r"[.,']", ' ', str(value).upper())).strip()
    value = re.sub(r'^(\d+)O(\d+)\b', r'\g<1>0\2', value)            # "2O777"
    value = re.sub(r'^(\d+)([A-Z]{3,})', r'\1 \2', value)           # "248ABOGADO"
    words = value.split()
    if len(words) < 2 or not re.match(r'\d', words[0]):
        return None
    number, words = words[0].split('-')[0], words[1:]
    if len(words) > 1 and words[0] in DIRECTIONS:
        words = words[1:]
    suffix = ''
    if len(words) > 1 and SUFFIX.get(words[-1], words[-1]) in SUFFIXES:
        suffix = SUFFIX.get(words[-1], words[-1])
        words = words[:-1]
    name = ' '.join(WORDS.get(w, w) for w in words)
    return number, re.sub(r'^AVE ', 'AVENIDA ', name), suffix


def kind(permit_type: str) -> str:
    """'solar' only for an issued PV permit. Plan checks, revisions and re-installs are kept apart."""
    t = re.sub(r'\s+', ' ', permit_type.upper()).strip()
    if 'SOL' not in t or 'SOLID' in t:
        return 'electrical' if t.startswith('ELECTRIC') else 'other'
    if re.search(r'REINST|RE- ?STALL|RESET|REPLACE', t):
        return 'solar_seen'
    if re.search(r'\bREV|FEES|POOL', t):
        return 'solar_other'
    if re.fullmatch(r'(SOLAR|.*(&|\bAND\b|\b7\b) ?SOLAR)', t):   # "P\C 7 SOLAR": & typed without shift
        return 'solar'
    return 'solar_plan_check'


def report_month(name: str) -> str:
    year = re.search(r'20\d\d', name)[0]
    return f'{year}-{next(i for i, m in enumerate(MONTHS, 1) if m[:3] in name.upper()):02d}'


def permit_date(value, month: str) -> str:
    """ISO day, or just the report's month when the cell is blank, mistyped or far from that month."""
    day = None
    if isinstance(value, datetime):
        day = value.date()
    elif isinstance(value, (int, float)) and 40000 < value < 60000:
        day = date(1899, 12, 30) + timedelta(days=int(value))
    elif isinstance(value, str):
        m = re.fullmatch(r'(\d{1,2})-([A-Z]{3})-(\d\d)', re.sub(r'\s', '', value.upper()))
        if m:
            try:
                day = datetime.strptime('-'.join(m.groups()).title(), '%d-%b-%y').date()
            except ValueError:
                pass
    middle = date.fromisoformat(month + '-15')
    return day.isoformat() if day and abs((day - middle).days) <= 50 else month


def _text(value) -> str:
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    return re.sub(r'\s+', ' ', str(value if value is not None else '')).strip()


def parse_sheet(rows: list[list], report: str) -> list[dict]:
    """One dict per permit row; `row` is the row number seen in Excel."""
    cols, out, month = None, [], report_month(report)
    for n, raw in enumerate(rows, 1):
        cells = [_text(c) for c in raw]
        upper = [c.upper() for c in cells]
        if 'ADDRESS' in upper and 'PERMIT TYPE' in upper:
            a = upper.index('ADDRESS')
            cols = (next(i for i, c in enumerate(upper) if re.match(r'PERMIT ?#', c)),
                    next(i for i, c in enumerate(upper) if re.match(r'CR ?#', c)), upper.index('DATE'),
                    upper.index('PERMIT TYPE'), a, a + 1)
            continue
        if not cols:
            continue
        permit, receipt, day, ptype, address, value = (cells[c] if c < len(cells) else '' for c in cols)
        if not address or not ptype:
            continue
        out.append({'permit': permit, 'receipt': receipt, 'date': permit_date(raw[cols[2]], month), 'type': ptype,
                    'address': address, 'valuation': value, 'report': report, 'row': n})
    if cols is None:
        raise ValueError('No header row: ' + report)
    return out


def canonical(address: str, parcels: dict) -> tuple[str, str]:
    """(county address, how): 'exact', 'spelling' (one clearly closest street with that house number) or 'none'.
    `parcels`: house number -> [(street name, suffix)]."""
    parsed = parse_address(address)
    if not parsed:
        return '', 'none'
    number, name, suffix = parsed
    here = parcels.get(number, [])
    same = [p for p in here if p[0] == name]
    same = [p for p in same if p[1] == suffix] or same
    how = 'exact'
    if not same:   # "San Gabriel" for San Gabriel Valley Dr
        same = [p for p in here if p[0].startswith(name + ' ')]
        same, how = (same, 'spelling') if len(same) == 1 else ([], how)
    if not same:
        flat = lambda s: s.replace(' ', '')
        scored = sorted(((SequenceMatcher(None, flat(name), flat(p[0])).ratio(), p) for p in here), reverse=True)
        best = [p for s, p in scored if s == scored[0][0]] if scored and scored[0][0] >= .8 else []
        rest = [s for s, p in scored if p not in best]
        if len({p[0] for p in best}) == 1 and (not rest or scored[0][0] - rest[0] >= .1):
            same, how = [p for p in best if p[1] == suffix] or best, 'spelling'
    if len(same) != 1:
        return '', 'none'
    return ' '.join(x for x in (number, *same[0]) if x), how


def fix_street(address: str, streets: set[str]) -> str:
    """New-tract homes have no parcel yet, but a misspelled street ("GARABALDI") can still be corrected."""
    parsed = parse_address(address)
    if not parsed or parsed[1] in streets:
        return ''
    close = [s for s in streets if SequenceMatcher(None, parsed[1], s).ratio() >= .87]
    return ' '.join(x for x in (parsed[0], close[0], parsed[2]) if x) if len(close) == 1 else ''


def _workbook(path: Path) -> list[list]:
    if path.read_bytes()[:2] == b'PK':
        import openpyxl
        sheet = openpyxl.load_workbook(path, data_only=True).worksheets[0]
        return [list(r) for r in sheet.iter_rows(values_only=True)]
    import xlrd
    sheet = xlrd.open_workbook(path).sheet_by_index(0)
    return [sheet.row_values(i) for i in range(sheet.nrows)]


def county_parcels() -> dict:
    """Every parcel address in Walnut's ZIP code, from LA County."""
    from concurrent.futures import ThreadPoolExecutor
    from . import county_lookup as C
    where = "SitusZIP LIKE '91789%'"
    ids = sorted(C._json(C.PARCEL_QUERY, {'where': where, 'returnIdsOnly': 'true'})['objectIds'])
    def page(start):   # by ID range: the server is very slow at sorted offsets
        batch = ids[start:start + 900]
        return C._json(C.PARCEL_QUERY, {'where': f'{where} AND OBJECTID >= {batch[0]} AND OBJECTID <= {batch[-1]}',
                                        'outFields': 'SitusAddress', 'returnGeometry': 'false'})['features']
    with ThreadPoolExecutor(max_workers=4) as pool:
        pages = list(pool.map(page, range(0, len(ids), 900)))
    if sum(map(len, pages)) != len(ids):
        raise RuntimeError('County parcel list came back incomplete')
    out = defaultdict(set)
    for f in (f for p in pages for f in p):
        if parsed := parse_address(f['attributes'].get('SitusAddress') or ''):
            out[parsed[0]].add(parsed[1:])
    return {k: sorted(v) for k, v in out.items()}


def build(folder: str) -> dict:
    files = sorted(p for p in Path(folder).rglob('*') if p.suffix.lower() in ('.xls', '.xlsx')
                   and not p.name.startswith('~'))
    parcels = county_parcels()
    records, reports = [], []
    streets = {name for v in parcels.values() for name, _ in v}
    for path in files:
        rows = parse_sheet(_workbook(path), path.name)
        for r in rows:
            r['county_address'], r['match'] = canonical(r['address'], parcels)
            if not r['county_address'] and (fixed := fix_street(r['address'], streets)):
                r['county_address'], r['match'] = fixed, 'street'
        records += rows
        reports.append({'report': path.name, 'month': report_month(path.name), 'records': len(rows)})
    reports.sort(key=lambda r: r['month'])
    data = {'built': datetime.now(timezone.utc).date().isoformat(), 'reports': reports, 'records': records}
    # mtime=0: the same reports always give the same file
    INDEX.write_bytes(gzip.compress(json.dumps(data, separators=(',', ':')).encode(), mtime=0))
    solar = [r for r in records if kind(r['type']) == 'solar']
    return {'reports': len(reports), 'records': len(records), 'match': dict(Counter(r['match'] for r in records)),
            'solar': len(solar), 'solar_match': dict(Counter(r['match'] for r in solar)),
            'homes_with_solar': len({r['county_address'] or r['address'] for r in solar})}


@lru_cache(maxsize=1)
def _load(mtime: float) -> dict:
    return json.loads(gzip.decompress(INDEX.read_bytes()))


def load() -> dict:
    return _load(INDEX.stat().st_mtime)


def lookup(address: str) -> list[dict]:
    """Every report row for one property, oldest first."""
    want = parse_address(address)
    if not want:
        return []
    hits = []
    for r in load()['records']:
        got = parse_address(r['county_address'] or r['address'])
        if got and got[:2] == want[:2]:
            hits.append((got[2], r))
    # "123 Oak Ct" must not pick up "123 Oak Dr"; a report that left the suffix out still counts
    if want[2] and any(s == want[2] for s, _ in hits):
        hits = [(s, r) for s, r in hits if s in ('', want[2])]
    elif want[2] and len({s for s, _ in hits if s}) > 1:
        hits = []
    return sorted((dict(r, kind=kind(r['type'])) for _, r in hits), key=lambda r: (r['date'], r['row']))


def report_rows(report: str) -> list[dict]:
    return [r for r in load()['records'] if r['report'] == report]


if __name__ == '__main__':
    import sys
    print(build(sys.argv[1]))
