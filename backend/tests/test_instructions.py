import io
import json

import pytest

from backend.core import instructions


def test_all_six_booklets_deduplicated_and_cached(tmp_path, monkeypatch):
    urls = [f'https://www.lego.com/cdn/product-assets/product.bi.core.pdf/{n}.pdf' for n in range(6)]
    page = ''.join(f'<a href="{url}">Download</a>' for url in urls + urls)
    calls = []
    def fetch(url):
        calls.append(url)
        return io.BytesIO(page.encode() if not url.endswith('.pdf') else b'%PDF-1.7\nbook\n%%EOF')
    monkeypatch.setattr(instructions, 'open_official', fetch)
    paths = instructions.fetch_official_instructions('31212-1', tmp_path)
    assert len(paths) == 6 and len(calls) == 7
    assert instructions.fetch_official_instructions('31212-1', tmp_path) == paths
    assert len(calls) == 7  # No network on a complete, verified cache.
    manifest = json.loads((tmp_path / instructions.MANIFEST).read_text())
    assert [item['url'] for item in manifest['files']] == urls
    paths[2].write_bytes(b'%PDF-corrupt')
    instructions.fetch_official_instructions('31212-1', tmp_path)
    assert len(calls) == 14  # Corruption cannot silently pass as complete instructions.


def test_partial_download_is_not_published(tmp_path, monkeypatch):
    urls = [f'https://www.lego.com/cdn/product-assets/product.bi.core.pdf/{n}.pdf' for n in range(2)]
    page = ''.join(f'<a href="{url}">Download</a>' for url in urls)
    def fetch(url):
        if url == urls[1]:
            return io.BytesIO(b'<html>Bad Gateway</html>')
        return io.BytesIO(page.encode() if not url.endswith('.pdf') else b'%PDF-1.7\n%%EOF')
    monkeypatch.setattr(instructions, 'open_official', fetch)
    with pytest.raises(ValueError, match='not a PDF'):
        instructions.fetch_official_instructions('31212-1', tmp_path)
    assert not list(tmp_path.glob('instructions-*.pdf'))
    assert not (tmp_path / instructions.MANIFEST).exists()


def test_only_official_pdf_links_are_downloaded():
    parser = instructions.PDFLinks('https://www.lego.com/en-nz/service/building-instructions/31212')
    parser.feed('<a href="https://evil.example/book.pdf">x</a>'
                '<a href="http://www.lego.com/cdn/product-assets/a.pdf">x</a>'
                '<a href="https://www.lego.com@evil.example/cdn/product-assets/a.pdf">x</a>'
                '<a href="/cdn/product-assets/product.bi.core.pdf/a.pdf">x</a>')
    assert parser.urls == ['https://www.lego.com/cdn/product-assets/product.bi.core.pdf/a.pdf']


def test_no_links_explains_manual_fallback(tmp_path, monkeypatch):
    monkeypatch.setattr(instructions, 'open_official', lambda url: io.BytesIO(b'<html>No instructions</html>'))
    with pytest.raises(ValueError, match='add the PDFs under Building instructions'):
        instructions.fetch_official_instructions('31212-1', tmp_path)
