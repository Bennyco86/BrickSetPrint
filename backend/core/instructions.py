"""Cache assembly PDFs linked by LEGO's official set instructions page."""
import hashlib
import json
import shutil
import tempfile
import time
from html.parser import HTMLParser
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urljoin, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

MAX_BOOKLETS = 40
MAX_PDF_BYTES = 250_000_000
PAGE_LIMIT = 8_000_000
MANIFEST = 'instructions-source.json'


def official_url(url):
    parsed = urlsplit(url)
    return (parsed.scheme == 'https' and parsed.hostname in {'www.lego.com', 'lego.com'}
            and not parsed.username and not parsed.password and parsed.port in {None, 443})


class OfficialRedirects(HTTPRedirectHandler):
    def redirect_request(self, request, fp, code, msg, headers, newurl):
        if not official_url(newurl):
            raise ValueError('LEGO redirected the download outside its official website')
        return super().redirect_request(request, fp, code, msg, headers, newurl)


def open_official(url):
    if not official_url(url):
        raise ValueError('Instructions must come from the official LEGO website')
    for attempt in range(3):
        try:
            return build_opener(OfficialRedirects()).open(
                Request(url, headers={'User-Agent': 'BrickGen/1.0 (private assembly instructions)'}), timeout=30)
        except HTTPError as error:
            if error.code not in {429, 500, 502, 503, 504} or attempt == 2:
                raise
        except (URLError, TimeoutError):
            if attempt == 2:
                raise
        time.sleep(1 + attempt)


class PDFLinks(HTMLParser):
    def __init__(self, page_url):
        super().__init__()
        self.page_url, self.urls = page_url, []

    def handle_starttag(self, tag, attrs):
        if tag != 'a':
            return
        url = urljoin(self.page_url, dict(attrs).get('href', ''))
        parsed = urlsplit(url)
        if (official_url(url) and parsed.path.startswith('/cdn/product-assets/')
                and parsed.path.lower().endswith('.pdf') and url not in self.urls):
            self.urls.append(url)


def cached_booklets(directory):
    """Only treat an automatic download as complete when every recorded PDF matches."""
    try:
        manifest = json.loads((directory / MANIFEST).read_text(encoding='utf-8'))
        files = manifest['files']
        if not 1 <= len(files) <= MAX_BOOKLETS:
            return None
        paths = []
        for number, item in enumerate(files, 1):
            path = directory / f'instructions-{number}.pdf'
            if item['file'] != path.name or not path.is_file():
                return None
            data = path.read_bytes()
            if not data.startswith(b'%PDF') or hashlib.sha256(data).hexdigest() != item['sha256']:
                return None
            paths.append(path)
        return paths
    except (OSError, ValueError, KeyError, TypeError):
        return None


def fetch_official_instructions(set_num, directory):
    """Return all booklets; a failed/partial download never becomes a successful cache."""
    directory = Path(directory)
    cached = cached_booklets(directory)
    if cached:
        return cached
    page_url = f'https://www.lego.com/en-nz/service/building-instructions/{set_num.split("-")[0]}'
    try:
        with open_official(page_url) as response:
            page = response.read(PAGE_LIMIT + 1)
        if len(page) > PAGE_LIMIT:
            raise ValueError('The instructions page exceeded the download limit')
        parser = PDFLinks(page_url)
        parser.feed(page.decode('utf-8'))
        if not parser.urls:
            raise ValueError('No downloadable assembly PDFs were linked on the official page')
        if len(parser.urls) > MAX_BOOKLETS:
            raise ValueError('The official page lists more booklets than this app supports')
        directory.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix='.instructions-', dir=directory) as staging:
            files = []
            for number, url in enumerate(parser.urls, 1):
                name = f'instructions-{number}.pdf'
                target = Path(staging) / name
                size, digest = 0, hashlib.sha256()
                with open_official(url) as response, target.open('wb') as handle:
                    while True:
                        chunk = response.read(128 * 1024)
                        if not chunk:
                            break
                        if size == 0 and not chunk.startswith(b'%PDF'):
                            raise ValueError(f'Booklet {number} was not a PDF')
                        size += len(chunk)
                        if size > MAX_PDF_BYTES:
                            raise ValueError(f'Booklet {number} exceeds 250 MB')
                        digest.update(chunk)
                        handle.write(chunk)
                if size == 0:
                    raise ValueError(f'Booklet {number} was empty')
                with target.open('rb') as handle:
                    handle.seek(max(0, size - 2048))
                    if b'%%EOF' not in handle.read():
                        raise ValueError(f'Booklet {number} was truncated')
                files.append({'file': name, 'url': url, 'bytes': size, 'sha256': digest.hexdigest()})
            # Publish only after every booklet has downloaded and passed basic PDF checks.
            manifest = Path(staging) / MANIFEST
            manifest.write_text(json.dumps({'set_num': set_num, 'page': page_url, 'files': files}, indent=2), encoding='utf-8')
            # The manifest also marks an interrupted publish as automatic, never as manual uploads.
            manifest.replace(directory / MANIFEST)
            for item in files:
                shutil.copyfile(Path(staging) / item['file'], directory / item['file'])
        return [directory / item['file'] for item in files]
    except (OSError, ValueError, UnicodeError) as error:
        raise ValueError('Could not include all official assembly instructions. '
                         'Check your connection and retry Build full-set print file, or download every booklet '
                         'from LEGO and add the PDFs under Building instructions, then build again. '
                         f'Detail: {error}') from None
