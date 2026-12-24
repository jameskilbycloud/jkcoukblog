#!/usr/bin/env python3
"""Pages in the built site that are not WordPress pages.

These are written from their own templates late in the build, after the
HTML transformer: the standalone tools (scripts/standalone/, copied by
copy_standalone_pages.py), /changelog/ and /stats/ (generate_changelog.py,
generate_stats_page.py) and the 404 body (generate_soft404_artefacts.py).

An incremental build seeds static-output from the previous deploy, so their
old copies are on disk when the earlier passes run. Those passes skip them:
the transformer would rewrite pages that are about to be replaced, and the
markdown export would publish tools and build reports as content (a full
build, which doesn't seed, never exported them).
"""

from pathlib import Path

STANDALONE_SRC = Path(__file__).resolve().parent / 'standalone'
GENERATED_LATER = ('404.html', 'changelog/index.html', 'stats/index.html')


def self_contained_pages(site_dir):
    """Paths, under site_dir, of every page that is not a WordPress page."""
    site_dir = Path(site_dir)
    pages = {site_dir / rel for rel in GENERATED_LATER}
    if STANDALONE_SRC.exists():
        pages |= {site_dir / p.relative_to(STANDALONE_SRC)
                  for p in STANDALONE_SRC.rglob('*.html')}
    return pages
