"""backup_wordpress_content.py: pagination, safe media paths, and that a bad
download (an HTML login page, an HTTP error) fails the backup."""

from pathlib import Path

import pytest
import requests

import backup_wordpress_content as b


class FakeResponse:
    def __init__(self, json_data=None, headers=None, status=200, body=b''):
        self._json = json_data
        self.headers = headers or {}
        self.status_code = status
        self._body = body

    def json(self):
        return self._json

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.HTTPError(f'{self.status_code}')

    def iter_content(self, _size):
        yield self._body


class FakeSession:
    def __init__(self, responder):
        self.responder = responder
        self.calls = []

    def get(self, url, params=None, **_kw):
        self.calls.append((url, dict(params or {})))
        return self.responder(url, params or {})


def test_fetch_all_follows_total_pages():
    pages = {1: [{'id': 1}, {'id': 2}], 2: [{'id': 3}]}
    s = FakeSession(lambda url, p: FakeResponse(pages[p['page']], {'X-WP-TotalPages': '2'}))
    items = b.fetch_all(s, 'https://wp', 'posts', {'status': 'any', 'context': 'edit'})
    assert [i['id'] for i in items] == [1, 2, 3]
    assert len(s.calls) == 2
    assert s.calls[0][1]['context'] == 'edit' and s.calls[0][1]['status'] == 'any'


def test_fetch_all_raises_on_http_error():
    s = FakeSession(lambda url, p: FakeResponse([], status=401))
    with pytest.raises(requests.HTTPError):
        b.fetch_all(s, 'https://wp', 'posts')


def test_fetch_all_rejects_non_list_payload():
    s = FakeSession(lambda url, p: FakeResponse({'code': 'rest_error'}))
    with pytest.raises(RuntimeError):
        b.fetch_all(s, 'https://wp', 'posts')


def test_media_relpath_keeps_uploads_path():
    assert b.media_relpath('https://wp/wp-content/uploads/2024/01/a.png') == Path('wp-content/uploads/2024/01/a.png')


@pytest.mark.parametrize('url', ['https://wp/', 'https://wp/wp-content/../../etc/passwd'])
def test_media_relpath_refuses_unsafe(url):
    with pytest.raises(ValueError):
        b.media_relpath(url)


def test_download_media_writes_files_and_reports_failures(tmp_path):
    def responder(url, _p):
        if url.endswith('ok.png'):
            return FakeResponse(headers={'Content-Type': 'image/png'}, body=b'PNG')
        if url.endswith('login.png'):
            return FakeResponse(headers={'Content-Type': 'text/html; charset=utf-8'}, body=b'<html>')
        return FakeResponse(status=404)

    media = [
        {'source_url': 'https://wp/wp-content/uploads/ok.png'},
        {'source_url': 'https://wp/wp-content/uploads/login.png'},
        {'source_url': 'https://wp/wp-content/uploads/gone.png'},
        {'source_url': ''},
    ]
    failed = b.download_media(FakeSession(responder), media, tmp_path)
    assert (tmp_path / 'wp-content/uploads/ok.png').read_bytes() == b'PNG'
    assert not (tmp_path / 'wp-content/uploads/login.png').exists()
    assert sorted(failed) == ['https://wp/wp-content/uploads/gone.png',
                              'https://wp/wp-content/uploads/login.png']


def test_read_only_extras_keeps_pages_the_account_cannot_edit():
    # context=edit leaves out the privacy policy page (admin-only editing);
    # the view list still has it, so it must not vanish from the backup.
    editable = [{'id': 1}, {'id': 2}]
    readable = [{'id': 1}, {'id': 2}, {'id': 3311, 'slug': 'privacy-policy-2'}]
    assert b.read_only_extras(editable, readable) == [
        {'id': 3311, 'slug': 'privacy-policy-2', '_backup_context': 'view'}]
    assert b.read_only_extras(readable, readable) == []
