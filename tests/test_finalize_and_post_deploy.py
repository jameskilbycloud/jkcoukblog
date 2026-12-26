"""finalize_output.py (the last write before publishing) and the post-deploy
helpers that replaced inline workflow shell: IndexNow URL selection and the
search-index KV upload."""

from datetime import datetime, timezone

import finalize_output
import submit_indexnow
import upload_search_index


def _page(root, rel, body='<html><head></head><body>x</body></html>'):
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(body, encoding='utf-8')
    return path


# ── finalize_output ──────────────────────────────────────────────────────

def test_security_txt_has_a_one_year_expiry():
    body = finalize_output.security_txt(datetime(2026, 1, 1, tzinfo=timezone.utc))
    assert 'Expires: 2027-01-01T00:00:00Z' in body
    assert body.startswith('Contact: mailto:')
    assert 'Canonical: https://jameskilby.co.uk/.well-known/security.txt' in body


def test_indexnow_key_file_is_published_byte_for_byte(tmp_path):
    key_file = tmp_path / '.indexnow_key'
    key_file.write_text('abc-123')
    site = tmp_path / 'site'
    site.mkdir()
    assert finalize_output.write_indexnow_key(site, key_file) == 'abc-123'
    assert (site / 'abc-123.txt').read_text() == 'abc-123'


def test_finalize_relativises_links_but_keeps_canonical(tmp_path, monkeypatch):
    monkeypatch.setattr(finalize_output, 'REPO_ROOT', tmp_path)  # no key file
    page = _page(tmp_path, 'a/index.html',
                 '<head><link rel="canonical" href="https://jameskilby.co.uk/a/"></head>'
                 '<body><a href="https://jameskilby.co.uk/b/">b</a></body>')
    (tmp_path / '_headers').write_text("/*\n  Content-Security-Policy: script-src 'self'\n")
    (tmp_path / '_worker.js').write_text('const C = /*__CSP_FROM_HEADERS_START__*/null/*__CSP_FROM_HEADERS_END__*/;')
    finalize_output.finalize(tmp_path)
    html = page.read_text()
    assert 'href="/b/"' in html
    assert 'href="https://jameskilby.co.uk/a/"' in html
    assert (tmp_path / '.well-known' / 'security.txt').exists()
    assert (tmp_path / 'security.txt').exists()


# ── submit_indexnow ──────────────────────────────────────────────────────

def _submitter(site, tmp_path):
    key = tmp_path / 'key'
    key.write_text('k')
    return submit_indexnow.IndexNowSubmitter('https://jameskilby.co.uk', site, key_location=key)


def test_indexnow_skips_404_noindex_and_noindex_paths(tmp_path):
    site = tmp_path / 'site'
    _page(site, 'index.html')
    _page(site, '2026/01/post/index.html')
    _page(site, '404.html')
    _page(site, 'changelog/index.html')                       # NOINDEX_PATH_PATTERNS
    _page(site, 'hidden/index.html',
          '<head><meta name="robots" content="noindex, follow"></head>')
    urls = _submitter(site, tmp_path).collect_urls()
    assert urls == ['https://jameskilby.co.uk/', 'https://jameskilby.co.uk/2026/01/post/']


def test_indexnow_only_submits_the_listed_changed_files(tmp_path):
    site = tmp_path / 'site'
    _page(site, 'index.html')
    _page(site, '2026/01/a/index.html')
    _page(site, '2026/01/b/index.html')
    urls = _submitter(site, tmp_path).collect_urls(
        ['public/2026/01/a/index.html', 'public/gone/index.html', 'public/x.css'])
    assert urls == ['https://jameskilby.co.uk/2026/01/a/']


def test_nothing_changed_is_success_not_failure(tmp_path):
    site = tmp_path / 'site'
    _page(site, 'index.html')
    assert _submitter(site, tmp_path).submit_all(only=[]) is True


# ── upload_search_index ──────────────────────────────────────────────────

def test_upload_skips_without_credentials(tmp_path, monkeypatch, capsys):
    index = tmp_path / 'search-index.json'
    index.write_text('[]')
    for name in upload_search_index.REQUIRED_ENV:
        monkeypatch.delenv(name, raising=False)
    called = []
    monkeypatch.setattr(upload_search_index, 'put_value', lambda *a: called.append(a))
    assert upload_search_index.main(['x', str(index)]) == 0
    assert not called
    assert 'Skipping' in capsys.readouterr().out


def test_upload_writes_the_current_key(tmp_path, monkeypatch):
    index = tmp_path / 'search-index.json'
    index.write_bytes(b'[{"t": 1}]')
    for name in upload_search_index.REQUIRED_ENV:
        monkeypatch.setenv(name, name.lower())
    called = []
    monkeypatch.setattr(upload_search_index, 'put_value', lambda *a: called.append(a))
    assert upload_search_index.main(['x', str(index)]) == 0
    assert called == [('cloudflare_api_token', 'cloudflare_account_id',
                       'kv_search_index_id', 'current', b'[{"t": 1}]')]
