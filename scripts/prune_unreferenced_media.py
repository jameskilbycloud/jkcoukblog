#!/usr/bin/env python3
"""Delete media-library files that nothing in the built site references.

The generator downloads only the uploads its pages reference, but an
incremental build is seeded from the previous site, which used to hold the
whole WordPress media library: images attached only to unpublished drafts,
sizes no page uses, files removed from a post. They stay public until
something deletes them, and every one costs an AVIF and a WebP encode.

A file under wp-content/uploads/ is kept when any text file in the site
(HTML, CSS, JS, JSON, XML, Markdown, txt) mentions its path, or when it is
an AVIF/WebP whose source image (same name, other extension) is kept. OG
cards (uploads/og/) are owned by generate_og_images.py and left alone.

Runs after `make derived` and before image optimisation, so nothing is
encoded only to be deleted. Refuses to run on a site with no HTML, and
refuses to delete more than --max-fraction of the uploads (default 0.75),
since that would more likely mean the references were not found than that
the site stopped using its images.

Usage: python3 scripts/prune_unreferenced_media.py ./static-output [--dry-run]
"""

import argparse
import re
import sys
from pathlib import Path
from urllib.parse import unquote

UPLOADS = Path('wp-content/uploads')
OWNED_ELSEWHERE = ('og',)  # top-level dirs under uploads/ another step manages
TEXT_SUFFIXES = {'.html', '.css', '.js', '.json', '.xml', '.md', '.txt', '.webmanifest'}
DERIVATIVE_SUFFIXES = {'.avif', '.webp'}
REF_RE = re.compile(r'/wp-content/uploads/([^"\'\s<>()?#,\\]+)')


def referenced_paths(site_dir: Path) -> set[str]:
    """Upload paths (relative to uploads/) mentioned in any text file."""
    refs = set()
    for f in site_dir.rglob('*'):
        if f.suffix.lower() not in TEXT_SUFFIXES or not f.is_file():
            continue
        text = f.read_text(errors='ignore').replace('\\/', '/')
        refs.update(unquote(m) for m in REF_RE.findall(text))
    return refs


def unreferenced_uploads(site_dir: Path, refs: set[str]) -> list[Path]:
    root = site_dir / UPLOADS
    files = [p for p in root.rglob('*') if p.is_file()
             and p.relative_to(root).parts[0] not in OWNED_ELSEWHERE]
    rel = {p: p.relative_to(root).as_posix() for p in files}

    kept = {p for p in files if rel[p] in refs}
    # A derivative stays with its source: <picture> conversion adds the
    # reference later in the pipeline, after this step has run.
    kept_stems = {p.with_suffix('') for p in kept}
    kept |= {p for p in files
             if p.suffix.lower() in DERIVATIVE_SUFFIXES and p.with_suffix('') in kept_stems}
    return sorted(p for p in files if p not in kept)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    parser.add_argument('site_dir', type=Path)
    parser.add_argument('--dry-run', action='store_true', help='report, delete nothing')
    parser.add_argument('--max-fraction', type=float, default=0.75,
                        help='refuse to delete more than this share of uploads')
    args = parser.parse_args(argv)

    site = args.site_dir
    root = site / UPLOADS
    if not root.is_dir():
        print(f'ℹ️  No {UPLOADS} in {site} — nothing to prune')
        return 0
    if not any(site.rglob('*.html')):
        print(f'❌ No HTML in {site}; refusing to prune media', file=sys.stderr)
        return 1

    refs = referenced_paths(site)
    total = sum(1 for p in root.rglob('*') if p.is_file())
    doomed = unreferenced_uploads(site, refs)
    size_mb = sum(p.stat().st_size for p in doomed) / 1e6
    print(f'🧹 {len(doomed)} of {total} upload files are not referenced ({size_mb:.1f} MB)')
    for p in doomed[:20]:
        print(f'   - {p.relative_to(root)}')
    if len(doomed) > 20:
        print(f'   … and {len(doomed) - 20} more')

    if total and len(doomed) / total > args.max_fraction:
        print(f'❌ That is more than {args.max_fraction:.0%} of uploads; refusing. '
              'Check that pages reference /wp-content/uploads/ paths, or pass '
              '--max-fraction.', file=sys.stderr)
        return 1
    if args.dry_run:
        return 0

    for p in doomed:
        p.unlink()
    for d in sorted((d for d in root.rglob('*') if d.is_dir()), reverse=True):
        if not any(d.iterdir()):
            d.rmdir()
    print(f'✅ Removed {len(doomed)} unreferenced upload files')
    return 0


if __name__ == '__main__':
    sys.exit(main())
