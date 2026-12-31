#!/usr/bin/env python3
"""Delete stylesheets under assets/ that nothing in the built site references.

The generator extracts each page's inline <style> blocks to
assets/css/<id>-<hash>.min.css, and html_transformer.py later inlines the
small ones back into the page and drops the <link>. The extracted file is
left behind, and an incremental build is seeded from the previous site, so
every superseded hash is carried forward for good. None of them is linked
from any page. assets/fonts/fonts.css is the same story: the @font-face
rules moved into brutalist-theme.css and nothing links it any more.

A stylesheet is kept when any other text file in the site (HTML, JS, JSON,
XML, _headers, _redirects, the Worker) mentions its file name, or when a
stylesheet that is kept does (an @import). Only *.css
under assets/ is considered: uploads are prune_unreferenced_media.py's job,
and JS is left alone because scripts are loaded by name from other scripts.

Runs as the last optimisation step, after every step that writes HTML or
CSS, so a sheet html_transformer.py has just inlined is seen as unused. The
next build is unaffected: it re-transforms from the raw pre-transform
snapshot (scripts/ci/generate_site.sh), which keeps its own copy of every
stylesheet.

Most of the stylesheets are unused in a normal build (19 of 22 the first
time this ran), so a percentage cap would always trip. Instead it refuses to
run on a site with no HTML, and refuses when *every* stylesheet looks unused:
the site's own theme is always linked, so that means the references were not
found, not that nothing is used.

Usage: python3 scripts/prune_unreferenced_assets.py ./static-output [--dry-run]
"""

import argparse
import sys
from pathlib import Path

ASSETS = Path('assets')
TEXT_SUFFIXES = {'.html', '.css', '.js', '.json', '.xml', '.txt', '.webmanifest'}
TEXT_NAMES = {'_headers', '_redirects'}


def site_text(site_dir: Path, skip: set[Path]) -> str:
    """Every text file in the site except the candidates themselves."""
    parts = []
    for f in site_dir.rglob('*'):
        if not f.is_file() or f in skip:
            continue
        if f.suffix.lower() in TEXT_SUFFIXES or f.name in TEXT_NAMES:
            parts.append(f.read_text(errors='ignore'))
    return '\n'.join(parts)


def unreferenced_stylesheets(site_dir: Path) -> tuple[list[Path], int]:
    """(stylesheets nothing references, total stylesheets under assets/)."""
    sheets = sorted(p for p in (site_dir / ASSETS).rglob('*.css') if p.is_file())
    # Roots are what the rest of the site mentions. Then anything a kept
    # sheet mentions (an @import) is kept too, until nothing changes. A sheet
    # mentioning itself, or two unused sheets mentioning each other, doesn't
    # count: neither is reachable from a page.
    text = site_text(site_dir, set(sheets))
    kept = {p for p in sheets if p.name in text}
    body = {p: p.read_text(errors='ignore') for p in sheets}
    while True:
        more = {p for p in sheets if p not in kept
                and any(p.name in body[k] for k in kept)}
        if not more:
            break
        kept |= more
    return [p for p in sheets if p not in kept], len(sheets)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    parser.add_argument('site_dir', type=Path)
    parser.add_argument('--dry-run', action='store_true', help='report, delete nothing')
    args = parser.parse_args(argv)

    site = args.site_dir
    if not (site / ASSETS).is_dir():
        print(f'ℹ️  No {ASSETS}/ in {site} — nothing to prune')
        return 0
    if not any(site.rglob('*.html')):
        print(f'❌ No HTML in {site}; refusing to prune stylesheets', file=sys.stderr)
        return 1

    doomed, total = unreferenced_stylesheets(site)
    size_kb = sum(p.stat().st_size for p in doomed) / 1024
    print(f'🧹 {len(doomed)} of {total} stylesheets under {ASSETS}/ are not referenced '
          f'({size_kb:.0f} KB)')
    for p in doomed:
        print(f'   - {p.relative_to(site)}')

    if total and len(doomed) == total:
        print('❌ No stylesheet is referenced at all; refusing. Check that pages '
              'still link their CSS.', file=sys.stderr)
        return 1
    if args.dry_run:
        return 0

    for p in doomed:
        p.unlink()
    print(f'✅ Removed {len(doomed)} unreferenced stylesheets')
    return 0


if __name__ == '__main__':
    sys.exit(main())
