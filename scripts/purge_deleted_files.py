#!/usr/bin/env python3
"""Purge files a deploy removed from the Cloudflare cache.

Deleting a file from the site doesn't take it offline: /wp-content/* is
served with a one-year immutable Cache-Control, so the edge keeps the old
copy. The deploy lists the non-HTML paths that disappeared between the
previous `site` commit and the new one (HTML is covered by the KV purge)
and this purges their URLs, 30 per request (the API limit for purge by URL).

Usage: python3 scripts/purge_deleted_files.py deleted-paths.txt
  deleted-paths.txt: one path per line, relative to the site root or
  prefixed with public/ (as `git diff --name-only` prints them).
Env: CLOUDFLARE_ZONE_ID, CLOUDFLARE_API_TOKEN (skips, exit 0, if unset).
"""

import json
import os
import sys
import time
import urllib.error
import urllib.request
from urllib.parse import quote

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from config import Config  # noqa: E402

BATCH = 30
API = 'https://api.cloudflare.com/client/v4/zones/{zone}/purge_cache'


def urls_for(paths, domain=Config.TARGET_DOMAIN):
    urls = []
    for line in paths:
        path = line.strip()
        if not path:
            continue
        path = path.removeprefix('public/')
        urls.append(f"{domain.rstrip('/')}/{quote(path)}")
    return urls


def purge(urls, zone, token, *, opener=urllib.request.urlopen, sleep=time.sleep):
    for i in range(0, len(urls), BATCH):
        body = json.dumps({'files': urls[i:i + BATCH]}).encode()
        for attempt in range(5):
            req = urllib.request.Request(
                API.format(zone=zone), data=body, method='POST',
                headers={'Authorization': f'Bearer {token}',
                         'Content-Type': 'application/json'})
            try:
                with opener(req, timeout=30) as resp:
                    result = json.load(resp)
                if not result.get('success'):
                    raise RuntimeError(f'Cloudflare purge failed: {result.get("errors")}')
                break
            except urllib.error.HTTPError as e:
                if e.code != 429 or attempt == 4:
                    raise
                sleep(2 ** attempt)  # rate-limited: back off and retry
        print(f'   purged {min(i + BATCH, len(urls))}/{len(urls)}')


def main(argv=None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if len(argv) != 1:
        print(__doc__, file=sys.stderr)
        return 2
    zone, token = os.environ.get('CLOUDFLARE_ZONE_ID'), os.environ.get('CLOUDFLARE_API_TOKEN')
    with open(argv[0]) as f:
        urls = urls_for(f)
    if not urls:
        print('ℹ️  No deleted files to purge')
        return 0
    if not zone or not token:
        print(f'⚠️  CLOUDFLARE_ZONE_ID/CLOUDFLARE_API_TOKEN not set — not purging {len(urls)} deleted file(s)')
        return 0
    print(f'🗑️  Purging {len(urls)} deleted file(s) from the Cloudflare cache...')
    purge(urls, zone, token)
    print('✅ Deleted files purged')
    return 0


if __name__ == '__main__':
    sys.exit(main())
