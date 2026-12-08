#!/usr/bin/env python3
"""Report the missing URLs real visitors hit, and suggest redirects for them.

The 404 page sends a Plausible custom event named "404" (see
generate_soft404_artefacts.write_404_html), so the "404" goal's page
breakdown is the list of missing URLs people actually landed on. For each:

  * bot probes (/wp-login.php, .env, xmlrpc, …) are ignored;
  * URLs that are live again, or already redirect, are reported as such
    (checked against the live site, not just the manifest);
  * the rest get the closest live page by slug similarity as a suggested
    redirect target.

`--apply` adds suggestions at or above --min-score to data/redirects.json,
which stamp_worker_manifest.py bakes into the Worker. Review the diff in a
PR — a wrong redirect is worse than a 404.

Plausible access uses the dashboard share link (PLAUSIBLE_SHARE_AUTH, or the
auth token scraped from the public /stats/ page).

    python3 scripts/report_404s.py                  # last 30 days, markdown to stdout
    python3 scripts/report_404s.py --period 7d --apply
"""

from __future__ import annotations

import argparse
import difflib
import json
import os
import re
import sys
from pathlib import Path

import requests

from config import Config

REDIRECTS_FILE = Path(__file__).resolve().parents[1] / 'data' / 'redirects.json'
BOT_PROBE_RE = re.compile(
    r'(\.php|\.asp|\.env|\.git|\.sql|\.bak|\.zip|xmlrpc|wp-(admin|login|includes|json)|'
    r'/cgi-bin|/admin|/vendor/|/\.well-known/(?!security))', re.I)
TIMEOUT = 20


def _site() -> str:
    return Config.TARGET_DOMAIN.rstrip('/')


def _norm(path: str) -> str:
    return path.rstrip('/') or '/'


def share_auth(session) -> str:
    token = os.environ.get('PLAUSIBLE_SHARE_AUTH')
    if token:
        return token
    html = session.get(f'{_site()}/stats/', timeout=TIMEOUT).text
    m = re.search(r'auth=([A-Za-z0-9_-]+)', html)
    if not m:
        raise SystemExit('No Plausible share auth: set PLAUSIBLE_SHARE_AUTH')
    return m.group(1)


def missing_paths(session, period: str) -> list[tuple[str, int]]:
    domain = Config.get_plausible_domain()
    filters = json.dumps([['is', 'event:goal', ['404']]])
    r = session.get(f'https://{Config.PLAUSIBLE_URL}/api/stats/{domain}/pages',
                    params={'period': period, 'limit': 500, 'filters': filters,
                            'auth': share_auth(session)}, timeout=TIMEOUT)
    r.raise_for_status()
    return [(row['name'], row['visitors']) for row in r.json().get('results', [])]


def live_paths(session) -> list[str]:
    r = session.get(f'{_site()}/path-manifest.json', timeout=TIMEOUT)
    r.raise_for_status()
    return r.json()


ARCHIVE_RE = re.compile(r'^/(category|tag|page|author)/|/page/\d+$')
# A live parent (/vmc for /vmc/rest) is a sensible target but a guess, so
# it scores just under the default --min-score: shown, never auto-applied.
PARENT_SCORE = 0.7


def suggest(path: str, live: list[str]) -> tuple[str | None, float]:
    """Closest live post/page by slug (last path segment), then by whole path."""
    slug = _norm(path).rsplit('/', 1)[-1].lower()
    best, score = None, 0.0
    live_set = set(live)
    parent = _norm(path)
    while '/' in parent.strip('/'):
        parent = parent.rsplit('/', 1)[0]
        if parent in live_set:
            best, score = parent, PARENT_SCORE
            break
    for candidate in live:
        if candidate == '/' or ARCHIVE_RE.search(candidate):
            continue
        cslug = candidate.rsplit('/', 1)[-1].lower()
        s = max(difflib.SequenceMatcher(None, slug, cslug).ratio(),
                difflib.SequenceMatcher(None, _norm(path).lower(), candidate.lower()).ratio())
        if s > score:
            best, score = candidate, s
    return (best + '/' if best else None), round(score, 2)


def classify(session, path: str, live_set: set[str], redirects: dict, live: list[str]):
    if BOT_PROBE_RE.search(path):
        return 'bot probe', None, None
    if _norm(path) in live_set:
        return 'live now', None, None
    if _norm(path) in {_norm(k) for k in redirects}:
        return 'in redirects.json', None, None
    try:
        r = session.get(f'{_site()}{path}', allow_redirects=False, timeout=TIMEOUT)
        if r.status_code in (301, 302, 307, 308):
            return 'already redirects', r.headers.get('Location'), None
        if r.status_code == 200:
            return 'live now', None, None
    except requests.RequestException:
        pass
    target, score = suggest(path, live)
    return 'suggest', target, score


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--period', default='30d', help='Plausible period (7d, 30d, 6mo, …)')
    ap.add_argument('--min-score', type=float, default=0.75)
    ap.add_argument('--apply', action='store_true', help='add confident suggestions to data/redirects.json')
    args = ap.parse_args()

    session = requests.Session()
    session.headers['User-Agent'] = 'jkcoukblog-404-report/1.0'
    data = json.loads(REDIRECTS_FILE.read_text(encoding='utf-8')) if REDIRECTS_FILE.exists() else {'redirects': {}}
    redirects = data.setdefault('redirects', {})
    live = live_paths(session)
    live_set = {_norm(p) for p in live}

    rows = []
    for path, visitors in missing_paths(session, args.period):
        status, target, score = classify(session, path, live_set, redirects, live)
        rows.append((path, visitors, status, target, score))

    print(f'## 404s seen by visitors ({args.period})\n')
    if not rows:
        print('No 404 events recorded.')
        return 0
    print('| Missing URL | Visitors | Status | Suggested target | Score |')
    print('|---|---|---|---|---|')
    added = 0
    for path, visitors, status, target, score in rows:
        apply = (status == 'suggest' and target and score is not None and score >= args.min_score)
        if apply and args.apply:
            redirects[_norm(path)] = target
            added += 1
        mark = ' ✅' if apply else ''
        print(f'| `{path}` | {visitors} | {status}{mark} | {f"`{target}`" if target else ""} | {score if score is not None else ""} |')

    if args.apply and added:
        data['redirects'] = dict(sorted(redirects.items()))
        REDIRECTS_FILE.write_text(json.dumps(data, indent=2) + '\n', encoding='utf-8')
        print(f'\nAdded {added} redirect(s) to {REDIRECTS_FILE} — review before merging.')
    elif not args.apply:
        print(f'\n✅ = would be added with --apply (score ≥ {args.min_score}).')
    return 0


if __name__ == '__main__':
    sys.exit(main())
