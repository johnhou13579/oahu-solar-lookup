"""Refresh the shipped Buena Park index. Install scripts/requirements-permit-reports.txt first."""
import concurrent.futures
import hashlib
from html.parser import HTMLParser
import json
from pathlib import Path
import sys
from urllib.parse import quote, urljoin
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from oahu_solar import buena_park as BP
from oahu_solar.arcadia import _get


class ReportLinks(HTMLParser):
    def __init__(self):
        super().__init__()
        self.links = []
    def handle_starttag(self, tag, attrs):
        href = dict(attrs).get('href', '')
        if tag == 'a' and '.pdf' in href.lower() and any(w in href.lower() for w in
                ['bldg', 'building', *map(str, range(2015, 2100))]):
            self.links.append(urljoin('https://www.buenapark.com/', href))


def main():
    cache = Path(sys.argv[1]) if len(sys.argv) > 1 else Path('/tmp/buena-park-reports')
    cache.mkdir(parents=True, exist_ok=True)
    links = ReportLinks()
    links.feed(_get(BP.REPORTS).decode())
    urls = list(dict.fromkeys(links.links))
    def download(url):
        path = cache / (hashlib.sha256(url.encode()).hexdigest()[:16] + '.pdf')
        try:
            # Refresh even existing PDFs; the city can replace a report at the same URL.
            content = _get(quote(url, safe=':/?=&%'), timeout=40)
            if not content.startswith(b'%PDF'):
                raise ValueError('Source did not return a PDF')
            path.write_bytes(content)
            return {'url': url, 'path': str(path)}
        except Exception as exc:
            return {'url': url, 'error': str(exc)}
    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
        manifest = list(pool.map(download, urls))
    target = cache / 'manifest.json'
    target.write_text(json.dumps(manifest))
    BP.build(target)


if __name__ == '__main__':
    main()
