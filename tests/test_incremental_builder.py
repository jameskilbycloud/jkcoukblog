"""Tests for the incremental build cache: URL routing, change detection,
thread-safety, and the config/generator fingerprint invalidation."""

import json
import threading
from pathlib import Path

import pytest

from incremental_builder import IncrementalBuilder


@pytest.fixture
def builder(tmp_path):
    return IncrementalBuilder(cache_file=str(tmp_path / 'cache.json'))


def test_cache_type_routing(builder):
    assert builder._get_cache_type('/2026/01/some-post/') == 'posts'
    assert builder._get_cache_type('/2026/01/some-post') == 'posts'
    assert builder._get_cache_type('/2026/01/') == 'pages'      # monthly archive
    assert builder._get_cache_type('/2026/') == 'pages'         # year archive
    assert builder._get_cache_type('/about-me/') == 'pages'
    assert builder._get_cache_type('/category/aws/') == 'pages'
    assert builder._get_cache_type('/tag/vmware/') == 'pages'
    assert builder._get_cache_type('/') == 'pages'


def test_has_changed_lifecycle(builder):
    url = '/2026/01/post/'
    assert builder.has_changed(url, 'h1', 'd1') is True          # never seen
    builder.mark_processed(url, 'h1', 'd1')
    assert builder.has_changed(url, 'h1', 'd1') is False         # unchanged
    assert builder.has_changed(url, 'h2', 'd1') is True          # content changed
    assert builder.has_changed(url, 'h1', 'd2') is True          # date changed


def test_mark_processed_is_thread_safe(builder):
    n_threads, per_thread = 8, 250

    def worker(start):
        for i in range(start, start + per_thread):
            builder.mark_processed(f'/2026/01/post-{i}/', f'h{i}', 'd')

    threads = [threading.Thread(target=worker, args=(k * per_thread,))
               for k in range(n_threads)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert len(builder.cache['posts']) == n_threads * per_thread


def test_cache_survives_reload_with_same_fingerprint(tmp_path):
    cache_file = str(tmp_path / 'cache.json')
    b1 = IncrementalBuilder(cache_file=cache_file)
    b1.mark_processed('/2026/01/post/', 'h1', 'd1')
    b1.finalize_build()

    b2 = IncrementalBuilder(cache_file=cache_file)
    assert '/2026/01/post/' in b2.cache['posts']
    assert b2.cache.get('environment_fingerprint')


def test_fingerprint_mismatch_clears_cache(tmp_path):
    cache_file = tmp_path / 'cache.json'
    b1 = IncrementalBuilder(cache_file=str(cache_file))
    b1.mark_processed('/2026/01/post/', 'h1', 'd1')
    b1.finalize_build()

    data = json.loads(cache_file.read_text())
    data['environment_fingerprint'] = 'stale'
    cache_file.write_text(json.dumps(data))

    b2 = IncrementalBuilder(cache_file=str(cache_file))
    assert b2.cache['posts'] == {}


def test_legacy_cache_without_fingerprint_is_cleared(tmp_path):
    cache_file = tmp_path / 'cache.json'
    cache_file.write_text(json.dumps({
        'posts': {'/2026/01/x/': {'hash': 'h'}},
        'pages': {}, 'assets': {},
        'last_build_time': '2026-01-01T00:00:00',
        'last_full_build': None,
    }))
    b = IncrementalBuilder(cache_file=str(cache_file))
    assert b.cache['posts'] == {}
    assert b.cache.get('environment_fingerprint')


def test_remove_stale_entries(builder):
    builder.mark_processed('/2026/01/keep/', 'h', 'd')
    builder.mark_processed('/2026/01/drop/', 'h', 'd')
    removed = builder.remove_stale_entries({'/2026/01/keep/'})
    assert removed == 1
    assert '/2026/01/keep/' in builder.cache['posts']
    assert '/2026/01/drop/' not in builder.cache['posts']


def test_watermark_is_build_start_in_utc(tmp_path):
    # The modified_after watermark must be the time fetching BEGAN, not the
    # time the build finished — a post edited mid-build is older than an
    # end-of-build stamp and would be skipped forever. It must also carry
    # an explicit UTC offset so runner/WP timezone drift can't shift it.
    from datetime import datetime, timezone

    before = datetime.now(timezone.utc)
    b = IncrementalBuilder(cache_file=str(tmp_path / 'cache.json'))
    after_init = datetime.now(timezone.utc)

    b.finalize_build(is_full_build=True)

    stamp = datetime.fromisoformat(b.cache['last_build_time'])
    assert stamp.tzinfo is not None
    assert before <= stamp <= after_init  # start-of-build, not finalize time
    assert b.cache['last_full_build'] == b.cache['last_build_time']


def test_modified_after_param_subtracts_overlap(builder):
    from datetime import datetime

    param = builder._modified_after_param('2026-07-01T12:00:00+00:00')
    stamp = datetime.fromisoformat(param)
    assert stamp == datetime.fromisoformat('2026-07-01T11:55:00+00:00')


def test_modified_after_param_handles_legacy_naive_stamp(builder):
    # Pre-fix caches hold naive local-time stamps; they must parse (as
    # runner-local), gain an offset, and still get the overlap.
    from datetime import datetime, timedelta

    param = builder._modified_after_param('2026-07-01T12:00:00')
    stamp = datetime.fromisoformat(param)
    assert stamp.tzinfo is not None
    naive_local = datetime.fromisoformat('2026-07-01T12:00:00').astimezone()
    assert stamp == naive_local - timedelta(minutes=5)


def test_should_rebuild_archives_accepts_legacy_naive_stamp(builder):
    # A recent naive last_full_build must NOT force a rebuild — the old
    # naive-minus-aware TypeError path silently rebuilt archives every run.
    from datetime import datetime

    builder.cache['last_full_build'] = datetime.now().isoformat()
    assert builder.should_rebuild_archives() is False

    builder.cache['last_full_build'] = '2020-01-01T00:00:00+00:00'
    assert builder.should_rebuild_archives() is True


# --- WordPress listing: a partial list must never pass for a complete one ---

class _Resp:
    def __init__(self, status, body=None, total_pages=None):
        self.status_code = status
        self._body = body if body is not None else []
        self.headers = {'X-WP-TotalPages': str(total_pages)} if total_pages else {}

    def json(self):
        return self._body


class _Session:
    """Serves one scripted response per page number."""

    def __init__(self, pages):
        self.pages = pages
        self.requested = []

    def get(self, url, params=None, timeout=None):
        page = params['page']
        self.requested.append(page)
        resp = self.pages[page]
        if isinstance(resp, Exception):
            raise resp
        return resp


def test_fetch_paginated_stops_at_total_pages(builder):
    session = _Session({1: _Resp(200, [{'id': 1}], 2), 2: _Resp(200, [{'id': 2}], 2)})
    items = builder._fetch_paginated(session, 'https://wp/wp-json/wp/v2/posts', {})
    assert [i['id'] for i in items] == [1, 2]
    assert session.requested == [1, 2]


def test_fetch_paginated_treats_400_past_the_end_as_done(builder):
    session = _Session({1: _Resp(200, [{'id': 1}]), 2: _Resp(400)})
    items = builder._fetch_paginated(session, 'https://wp/wp-json/wp/v2/posts', {})
    assert [i['id'] for i in items] == [1]


@pytest.mark.parametrize('failure', [_Resp(500), _Resp(403), TimeoutError('slow')])
def test_fetch_paginated_raises_instead_of_returning_a_partial_list(builder, failure):
    from incremental_builder import WordPressListingError

    session = _Session({1: _Resp(200, [{'id': 1}]), 2: failure})
    with pytest.raises(WordPressListingError):
        builder._fetch_paginated(session, 'https://wp/wp-json/wp/v2/posts', {})


def test_first_page_400_is_an_error_not_an_empty_site(builder):
    from incremental_builder import WordPressListingError

    with pytest.raises(WordPressListingError):
        builder._fetch_paginated(_Session({1: _Resp(400)}), 'https://wp/x', {})


def test_finalize_can_hold_the_watermark(builder):
    builder.cache['last_build_time'] = '2026-01-01T00:00:00+00:00'
    builder.mark_processed('/2026/01/post/', 'h', 'd')
    builder.finalize_build(advance_watermark=False)

    saved = json.loads(builder.cache_file.read_text())
    assert saved['last_build_time'] == '2026-01-01T00:00:00+00:00'
    assert '/2026/01/post/' in saved['posts']


def test_finalize_advances_the_watermark_by_default(builder):
    builder.cache['last_build_time'] = '2026-01-01T00:00:00+00:00'
    builder.finalize_build()
    saved = json.loads(builder.cache_file.read_text())
    assert saved['last_build_time'] != '2026-01-01T00:00:00+00:00'


def test_fingerprint_follows_the_generators_imports(tmp_path):
    (tmp_path / 'wp_to_static_generator.py').write_text(
        'import os\nfrom config import Config\nimport chrome\n')
    (tmp_path / 'config.py').write_text('X = 1\n')
    (tmp_path / 'chrome.py').write_text('from helpers.sub import y\nimport helpers\n')
    (tmp_path / 'helpers.py').write_text('Z = 2\n')
    (tmp_path / 'unrelated.py').write_text('import config\n')
    assert IncrementalBuilder.generator_modules(tmp_path, 'wp_to_static_generator.py') == [
        'chrome.py', 'config.py', 'helpers.py', 'wp_to_static_generator.py']


def test_real_generator_closure_includes_its_helper_modules():
    scripts = Path(__file__).resolve().parent.parent / 'scripts'
    modules = IncrementalBuilder.generator_modules(scripts, IncrementalBuilder.FINGERPRINT_ROOT)
    # header_footer_chrome.py renders the search box on every page: a change
    # to it shipped to no cached page until it was part of the fingerprint.
    for name in ('config.py', 'wp_to_static_generator.py', 'header_footer_chrome.py',
                 'head_chrome_optimizations.py', 'asset_pipeline.py'):
        assert name in modules
    assert 'optimize_css.py' not in modules
