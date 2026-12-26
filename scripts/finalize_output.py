#!/usr/bin/env python3
"""Last build step before publishing: the deploy-only files plus relative URLs.

Runs over the built site directory after validation and before it is moved
to public/ and published:

  1. the IndexNow key file (<key>.txt at the site root), from .indexnow_key
  2. security.txt (RFC 9116) at /.well-known/ and the root, with a rolling
     one-year expiry
  3. absolute https://<TARGET_DOMAIN>/ URLs rewritten to root-relative
     (convert_to_staging.py), so the build also works on the pages.dev host
  4. the hashes of every inline script and handler added to the CSP in the
     built _headers and _worker.js (csp_hashes.py), last because a hash is of
     the exact bytes a page ships

Nothing after this step rewrites the files, so what is published is exactly
what this leaves on disk.

Usage:
    python3 scripts/finalize_output.py ./static-output
"""

from __future__ import annotations

import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

from config import Config
from convert_to_staging import process_directory
from csp_hashes import CspError, stamp as stamp_csp_hashes

REPO_ROOT = Path(__file__).resolve().parent.parent
SECURITY_CONTACT = 'mailto:security@jameskilby.cloud'


def write_indexnow_key(site_dir: Path, key_file: Path = REPO_ROOT / '.indexnow_key') -> str | None:
    """Publish the IndexNow key at /<key>.txt (what search engines fetch to
    verify a submission). Returns the key, or None when there is none."""
    if not key_file.exists():
        print('ℹ️  No .indexnow_key — skipping the IndexNow key file')
        return None
    key = key_file.read_text(encoding='utf-8').strip()
    (site_dir / f'{key}.txt').write_text(key, encoding='utf-8')
    print(f'✅ IndexNow key file written: {key}.txt')
    return key


def security_txt(now: datetime | None = None) -> str:
    """RFC 9116 security.txt with a rolling one-year expiry."""
    now = now or datetime.now(timezone.utc)
    expires = (now + timedelta(days=365)).strftime('%Y-%m-%dT%H:%M:%SZ')
    return (
        f'Contact: {SECURITY_CONTACT}\n'
        f'Expires: {expires}\n'
        'Preferred-Languages: en\n'
        f'Canonical: {Config.TARGET_DOMAIN.rstrip("/")}/.well-known/security.txt\n'
    )


def write_security_txt(site_dir: Path, now: datetime | None = None) -> None:
    body = security_txt(now)
    well_known = site_dir / '.well-known'
    well_known.mkdir(parents=True, exist_ok=True)
    (well_known / 'security.txt').write_text(body, encoding='utf-8')
    (site_dir / 'security.txt').write_text(body, encoding='utf-8')
    print('✅ security.txt written')


def finalize(site_dir: Path) -> None:
    write_indexnow_key(site_dir)
    write_security_txt(site_dir)
    process_directory(site_dir)
    stamp_csp_hashes(site_dir)


def main(argv: list[str]) -> int:
    site_dir = Path(argv[1] if len(argv) > 1 else './static-output')
    if not site_dir.is_dir():
        print(f'❌ Not a directory: {site_dir}', file=sys.stderr)
        return 1
    try:
        finalize(site_dir)
    except CspError as e:
        print(f'❌ {e}', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv))
