#!/usr/bin/env python3
"""Seed content_dates.py's ledger from WordPress revision history.

Run once, locally (it needs WP_AUTH_TOKEN, and CF_ACCESS_CLIENT_ID/SECRET when
off the self-hosted runner). For every published post and page it walks the
revisions newest → oldest and stops at the first one whose text differs
substantively (content_dates.is_substantive) from the current text. The
seed date is the revision just after that — when the text last became what
it is now — so link/typo sweeps (2026-11-16, 2026-12-05, …) don't count.

Writes data/content-dates-seed.json ({url_path: iso_date}). Commit it; the
build only uses it for URLs the published ledger doesn't know yet.

    python3 scripts/bootstrap_content_dates.py [--dry-run]
"""

from __future__ import annotations

import json
import sys
from datetime import datetime, timezone
from urllib.parse import urlparse

from config import Config
from content_dates import SEED_PATH, is_substantive, paragraph_hashes_from_html
from wp_session import build_session_from_env


def _dt(gmt: str) -> datetime:
    return datetime.fromisoformat(gmt).replace(tzinfo=timezone.utc)


def _paged(session, url, params):
    page = 1
    while True:
        r = session.get(url, params={**params, 'per_page': 100, 'page': page}, timeout=60)
        r.raise_for_status()
        items = r.json()
        yield from items
        if page >= int(r.headers.get('X-WP-TotalPages', 1)):
            return
        page += 1


def seed_date(item, revisions) -> tuple[datetime, int]:
    """(date the current text was reached, number of revisions inspected)."""
    current = paragraph_hashes_from_html(item['content']['rendered'])
    published = _dt(item['date_gmt'])
    effective = _dt(item['modified_gmt'])
    revs = sorted(revisions, key=lambda r: r['modified_gmt'], reverse=True)
    for rev in revs:
        if is_substantive(paragraph_hashes_from_html(rev['content']['rendered']), current):
            break
        effective = _dt(rev['modified_gmt'])
    return max(effective, published), len(revs)


def main() -> int:
    dry_run = '--dry-run' in sys.argv
    session = build_session_from_env()
    api = Config.WP_URL.rstrip('/') + '/wp-json/wp/v2'
    seed = {}
    for kind in ('posts', 'pages'):
        for item in _paged(session, f'{api}/{kind}',
                           {'status': 'publish', 'context': 'edit',
                            '_fields': 'id,link,date_gmt,modified_gmt,content'}):
            revisions = list(_paged(session, f"{api}/{kind}/{item['id']}/revisions",
                                    {'context': 'edit', '_fields': 'modified_gmt,content'}))
            date, n = seed_date(item, revisions)
            path = urlparse(item['link']).path or '/'
            seed[path] = date.isoformat(timespec='seconds')
            wp_mod = _dt(item['modified_gmt'])
            flag = '  ← held back' if date.date() < wp_mod.date() else ''
            print(f"{path:90} WP {wp_mod:%Y-%m-%d}  seed {date:%Y-%m-%d}  ({n} revs){flag}")

    print(f"\n{len(seed)} URLs seeded")
    if dry_run:
        print('(dry run — nothing written)')
        return 0
    SEED_PATH.parent.mkdir(parents=True, exist_ok=True)
    SEED_PATH.write_text(json.dumps(dict(sorted(seed.items())), indent=1) + '\n', encoding='utf-8')
    print(f'Wrote {SEED_PATH}')
    return 0


if __name__ == '__main__':
    sys.exit(main())
