#!/usr/bin/env python3
"""
Export WordPress content through the REST API for the backup workflow.

Writes into OUT_DIR:
  posts.json, pages.json   every post/page in any status, with context=edit so
                           the raw block markup is kept (the rendered HTML
                           alone cannot be restored into the editor)
  categories.json, tags.json
  media/media_index.json   the media library metadata
  media/files/...          every media file, under its uploads path

Fails (non-zero exit) if any request or media download fails, so a partial
backup never looks like a good one. The database dump is a separate step
(scripts/ci/wordpress_backup_db.sh); this export is the readable copy.

Usage:
    python3 scripts/backup_wordpress_content.py OUT_DIR
Needs WP_AUTH_TOKEN (and CF_ACCESS_CLIENT_* off the self-hosted runner).
"""

import argparse
import json
import sys
from pathlib import Path
from urllib.parse import urlparse

from config import Config
from wp_session import build_session_from_env

PER_PAGE = 100
TIMEOUT = 60


def fetch_all(session, base_url: str, endpoint: str, params: dict | None = None) -> list:
    """Every item of a paginated WP REST collection, following X-WP-TotalPages."""
    items, page = [], 1
    while True:
        query = {'per_page': PER_PAGE, 'page': page, **(params or {})}
        r = session.get(f'{base_url}/wp-json/wp/v2/{endpoint}', params=query, timeout=TIMEOUT)
        r.raise_for_status()
        batch = r.json()
        if not isinstance(batch, list):
            raise RuntimeError(f'{endpoint}: expected a list, got {type(batch).__name__}')
        items.extend(batch)
        total_pages = int(r.headers.get('X-WP-TotalPages', 1))
        if not batch or page >= total_pages:
            return items
        page += 1


def read_only_extras(editable: list, readable: list) -> list:
    """Items in the view-context list that the edit-context list left out.

    context=edit silently drops anything the account may read but not edit,
    such as the privacy policy page, which only administrators can edit. Those
    still belong in the backup, so they are kept from the view list and marked
    with "_backup_context": "view" (no content.raw; the database dump has it).
    """
    have = {i['id'] for i in editable}
    return [{**i, '_backup_context': 'view'} for i in readable if i['id'] not in have]


def media_relpath(source_url: str) -> Path:
    """Where a media file goes under media/files: its URL path, minus the leading slash.

    Refuses paths that would escape the backup directory.
    """
    rel = Path(urlparse(source_url).path.lstrip('/'))
    if not rel.parts or '..' in rel.parts:
        raise ValueError(f'unsafe media path: {source_url!r}')
    return rel


def download_media(session, media: list, files_dir: Path) -> list[str]:
    """Download every media item's source_url. Returns the URLs that failed."""
    failed = []
    for item in media:
        url = item.get('source_url')
        if not url:
            continue
        try:
            dest = files_dir / media_relpath(url)
            r = session.get(url, timeout=TIMEOUT, stream=True)
            r.raise_for_status()
            ctype = r.headers.get('Content-Type', '')
            if ctype.startswith('text/html'):
                # A Cloudflare Access login page or WP error page, not the file.
                raise RuntimeError(f'got HTML instead of the file ({ctype})')
            dest.parent.mkdir(parents=True, exist_ok=True)
            with open(dest, 'wb') as f:
                for chunk in r.iter_content(65536):
                    f.write(chunk)
        except Exception as e:  # noqa: BLE001 — report every failure, then fail once
            print(f'  ✗ {url}: {e}', file=sys.stderr)
            failed.append(url)
    return failed


def write_json(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding='utf-8')


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    parser.add_argument('out_dir', type=Path)
    args = parser.parse_args()

    base = Config.WP_URL
    session = build_session_from_env(user_agent='jkcoukblog-backup/1.0')
    out = args.out_dir

    for endpoint in ('posts', 'pages'):
        items = fetch_all(session, base, endpoint, {'status': 'any', 'context': 'edit'})
        readable = fetch_all(session, base, endpoint, {'status': 'any', 'context': 'view'})
        extra = read_only_extras(items, readable)
        if extra:
            print(f'  {len(extra)} {endpoint} readable but not editable by this account '
                  f'(saved without raw markup): {", ".join(str(i["id"]) for i in extra)}')
        items += extra
        write_json(out / f'{endpoint}.json', items)
        print(f'Saved {len(items)} {endpoint}')

    for endpoint in ('categories', 'tags'):
        items = fetch_all(session, base, endpoint, {'context': 'edit'})
        write_json(out / f'{endpoint}.json', items)
        print(f'Saved {len(items)} {endpoint}')

    media = fetch_all(session, base, 'media', {'context': 'edit'})
    write_json(out / 'media' / 'media_index.json', media)
    print(f'Found {len(media)} media items')

    failed = download_media(session, media, out / 'media' / 'files')
    wanted = sum(1 for m in media if m.get('source_url'))
    print(f'Downloaded {wanted - len(failed)}/{wanted} media files')
    if failed:
        print(f'::error::{len(failed)} media file(s) failed to download', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
