"""Only media that published pages reference reaches the public site.

The build used to download the whole WordPress media library, which put
images attached only to unpublished drafts on jameskilby.co.uk (and every
unused size through AVIF/WebP encoding). Now:
- asset_pipeline queues the uploads a page mentions, wherever it mentions
  them (src, srcset, href, meta, JSON-LD);
- prune_unreferenced_media removes what nothing references, including what
  the seed carried forward;
- purge_deleted_files takes removed files out of the Cloudflare cache.
"""

import io
import json
import sys
import urllib.error
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'scripts'))

from asset_pipeline import AssetPipeline  # noqa: E402
import prune_unreferenced_media as prune  # noqa: E402
import purge_deleted_files as purge  # noqa: E402

WP = 'https://wp.example'
SITE = 'https://site.example'
UP = '/wp-content/uploads/2026/01'


def _pipeline():
    return AssetPipeline(None, WP, SITE, Path('.'), set())


def test_uploads_queued_from_every_kind_of_reference():
    html = f'''
      <meta property="og:image" content="{WP}{UP}/og.png">
      <a href="{UP}/full.png"><img src="{WP}{UP}/full-300x200.png"
         srcset="{WP}{UP}/full-768x512.png 768w, {UP}/full-1024x683.png 1024w"></a>
      <script type="application/ld+json">{{"image":"{WP.replace('/', chr(92) + '/')}\\/wp-content\\/uploads\\/2026\\/01\\/ld.png"}}</script>
      <a href="{UP}/My%20File.pdf?download=1">pdf</a>
      <img src="https://cdn.other.example/wp-content/uploads/2026/01/theirs.png">
    '''
    p = _pipeline()
    p._queue_upload_references(html)
    assert p.downloaded_assets == {
        f'{WP}{UP}/{name}' for name in
        ('og.png', 'full.png', 'full-300x200.png', 'full-768x512.png',
         'full-1024x683.png', 'ld.png', 'My File.pdf')
    }


def _site(tmp_path, html, files):
    (tmp_path / 'index.html').write_text(html)
    for rel in files:
        f = tmp_path / 'wp-content/uploads' / rel
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_bytes(b'x')
    return tmp_path


def _left(site):
    root = site / 'wp-content/uploads'
    return sorted(p.relative_to(root).as_posix() for p in root.rglob('*') if p.is_file())


def test_prune_keeps_referenced_files_and_their_derivatives(tmp_path):
    site = _site(tmp_path, '<img src="/wp-content/uploads/2026/01/used.png">', [
        '2026/01/used.png', '2026/01/used.avif', '2026/01/used.webp',
        '2026/02/draft-only.png', '2026/02/draft-only.avif',
        '2026/01/used-150x150.png',
        'og/some-post.png',
    ])
    assert prune.main([str(site)]) == 0
    assert _left(site) == ['2026/01/used.avif', '2026/01/used.png', '2026/01/used.webp',
                           'og/some-post.png']
    assert not (site / 'wp-content/uploads/2026/02').exists()  # emptied dir removed


def test_prune_reads_references_from_css_json_and_escaped_json(tmp_path):
    site = _site(tmp_path, '<p>no images</p>', ['a.png', 'b.png', 'c.png', 'd.png'])
    (site / 'style.css').write_text('body{background:url(/wp-content/uploads/a.png)}')
    (site / 'search-index.json').write_text('{"img":"https:\\/\\/x\\/wp-content\\/uploads\\/b.png"}')
    (site / 'feed.xml').write_text('<enclosure url="https://x/wp-content/uploads/c.png"/>')
    assert prune.main([str(site)]) == 0
    assert _left(site) == ['a.png', 'b.png', 'c.png']


def test_prune_refuses_to_delete_most_uploads(tmp_path):
    site = _site(tmp_path, '<p>references nothing</p>', ['a.png', 'b.png'])
    assert prune.main([str(site)]) == 1
    assert _left(site) == ['a.png', 'b.png']


def test_prune_dry_run_deletes_nothing(tmp_path):
    site = _site(tmp_path, '<img src="/wp-content/uploads/a.png">', ['a.png', 'b.png'])
    assert prune.main([str(site), '--dry-run']) == 0
    assert _left(site) == ['a.png', 'b.png']


def test_prune_refuses_without_html(tmp_path):
    f = tmp_path / 'wp-content/uploads/a.png'
    f.parent.mkdir(parents=True)
    f.write_bytes(b'x')
    assert prune.main([str(tmp_path)]) == 1
    assert f.exists()


def test_purge_urls_from_git_paths():
    assert purge.urls_for(['public/wp-content/uploads/a b.png\n', '\n', 'robots.txt'],
                          domain='https://site.example/') == [
        'https://site.example/wp-content/uploads/a%20b.png',
        'https://site.example/robots.txt',
    ]


class _Resp(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def test_purge_batches_of_30_and_retries_rate_limits():
    calls, failed_once = [], []

    def opener(req, timeout):
        if not failed_once:
            failed_once.append(1)
            raise urllib.error.HTTPError(req.full_url, 429, 'rate limited', {}, None)
        calls.append(json.loads(req.data)['files'])
        return _Resp(b'{"success": true}')

    urls = [f'https://site.example/{i}.png' for i in range(65)]
    purge.purge(urls, 'zone', 'token', opener=opener, sleep=lambda s: None)
    assert [len(c) for c in calls] == [30, 30, 5]
    assert [u for c in calls for u in c] == urls


def test_purges_again_after_the_deleted_files_stop_being_served():
    events = []
    statuses = iter([200, 200, 404])   # old deployment, then the new one
    purge.purge_until_gone(
        ['https://site.example/a.png'], 'zone', 'token',
        purge_fn=lambda urls, z, t: events.append('purge'),
        wait_fn=lambda urls: events.append(
            'gone' if purge.wait_until_gone(urls, status=lambda u: next(statuses),
                                            sleep=lambda s: None) else 'timeout'),
        sleep=lambda s: events.append('settle'))
    assert events == ['purge', 'gone', 'settle', 'purge']


def test_wait_gives_up_after_the_limit():
    assert purge.wait_until_gone(['https://site.example/a.png'], status=lambda u: 200,
                                 sleep=lambda s: None, limit_s=30) is False
