#!/usr/bin/env python3
"""Check every link in the body of every sitemap page on the live site.

Classifies each unique link:

  broken      404/410, DNS failure, TLS/connection error
  moved       final domain differs from the last run's (data/link-baseline.json)
              — catches lapsed domains taken over by spam (veeamug.uk → a
              gambling site, Dec 2026) and products that moved
  login       lands on a sign-in page and isn't labelled "(… login required)"
  blocked     401/403/406/429/999 — bot protection; unverified, not broken
  ok

Only `<a>` tags inside `.entry-content` are checked (navigation, footer and
related-post cards are the theme's job). The baseline is rewritten on every
run, so a move is reported once; fix it or it becomes the new normal.

    python3 scripts/check_links.py                 # markdown to stdout, updates the baseline
    python3 scripts/check_links.py --no-baseline   # don't read or write the baseline

Used by monthly_seo_report.py (--links) to add a "Link health" section.
"""

from __future__ import annotations

import argparse
import concurrent.futures as cf
import json
import re
import sys
import threading
import time
from collections import defaultdict
from pathlib import Path
from urllib.parse import urldefrag, urljoin, urlparse

import requests
from bs4 import BeautifulSoup

from config import Config

BASELINE = Path(__file__).resolve().parents[1] / 'data' / 'link-baseline.json'
# URL prefixes that are fine as they are: deliberate "go to your account"
# instructions and the site's own public dashboard. One per line, '#' comments.
IGNORE_FILE = Path(__file__).resolve().parents[1] / 'data' / 'link-check-ignore.txt'
UA = {
    'User-Agent': 'Mozilla/5.0 (Macintosh; Intel Mac OS X 14_0) AppleWebKit/537.36 '
                  '(KHTML, like Gecko) Chrome/131.0 Safari/537.36',
    'Accept': 'text/html,application/xhtml+xml,*/*;q=0.8',
    'Accept-Language': 'en-GB',
}
TIMEOUT = 25
BLOCKED = {401, 403, 406, 429, 999}
BROKEN = {404, 410}
LOGIN_URL_RE = re.compile(
    r'/(login|signin|sign-in|auth-required)\b|access\.broadcom\.com|accounts\.google\.com|'
    r'login\.microsoftonline\.com|/sso/|okta\.com', re.I)
LABEL_RE = re.compile(r'^\s*\((?:[^)]*\s)?login required\)', re.I)
# Expected cross-domain hops that aren't news (shorteners, canonical hosts).
EXPECTED_HOPS = {
    'amzn.to': 'amazon.', 'youtu.be': 'youtube.com', 'bit.ly': '', 't.co': '',
}


def site() -> str:
    return Config.TARGET_DOMAIN.rstrip('/')


def registrable(host: str) -> str:
    """Rough registrable domain (last two labels; three for .co.uk-style)."""
    parts = (host or '').lower().split('.')
    if len(parts) >= 3 and parts[-2] in ('co', 'com', 'org', 'net', 'ac', 'gov') and len(parts[-1]) == 2:
        return '.'.join(parts[-3:])
    return '.'.join(parts[-2:])


def sitemap_pages(session) -> list[str]:
    xml = session.get(f'{site()}/sitemap.xml', timeout=TIMEOUT).text
    locs = re.findall(r'<loc>([^<]+)</loc>', xml)
    return [u for u in locs if not u.endswith('.xml') and '/wp-content/' not in u]


def harvest(session, page: str) -> list[dict]:
    soup = BeautifulSoup(session.get(page, headers=UA, timeout=TIMEOUT).text, 'html.parser')
    root = soup.select_one('.entry-content')
    if root is None:
        return []
    out = []
    for a in root.find_all('a', href=True):
        href = urldefrag(urljoin(page, a['href'].strip()))[0]
        if not href.startswith(('http://', 'https://')):
            continue
        after = a.next_sibling if isinstance(a.next_sibling, str) else ''
        out.append({'url': href, 'page': page, 'text': a.get_text(' ', strip=True)[:60],
                    'labelled': bool(LABEL_RE.match(after or ''))})
    return out


# The retry identifies honestly as a script: some sites drop connections that
# claim to be Chrome but don't fingerprint like it (penguinpunk.net), yet
# serve a plain client fine.
PLAIN_UA = {'User-Agent': 'jkcoukblog-link-check/1.0 (+https://jameskilby.co.uk/)', 'Accept': '*/*'}


# One request at a time per host, with a short gap: many links point at the
# same few hosts (web.archive.org, techdocs.broadcom.com) and parallel bursts
# get throttled into false "broken" results.
_HOST_LOCKS: dict[str, threading.Lock] = defaultdict(threading.Lock)
HOST_GAP_S = 1.0


def probe(url: str, attempts: int = 2) -> dict:
    with _HOST_LOCKS[urlparse(url).hostname or '']:
        try:
            return _probe(url, attempts)
        finally:
            time.sleep(HOST_GAP_S)


def _probe(url: str, attempts: int = 2) -> dict:
    """GET with redirects; one retry (with a plain UA) so a flaky or picky
    server isn't reported as broken."""
    for attempt in range(attempts):
        try:
            headers = UA if attempt == 0 else PLAIN_UA
            r = requests.get(url, headers=headers, timeout=TIMEOUT, allow_redirects=True, stream=True)
            r.close()
            if r.status_code >= 500 and attempt + 1 < attempts:
                continue
            return {'status': r.status_code, 'final': r.url, 'error': None}
        except requests.RequestException as exc:
            if attempt + 1 == attempts:
                return {'status': None, 'final': None, 'error': type(exc).__name__}
    return {'status': None, 'final': None, 'error': 'unreachable'}


def load_ignore() -> tuple[str, ...]:
    if not IGNORE_FILE.exists():
        return ()
    lines = (l.split('#', 1)[0].strip() for l in IGNORE_FILE.read_text().splitlines())
    return tuple(l for l in lines if l)


def classify(url: str, result: dict, labelled: bool, previous_final: str | None) -> str:
    status, final = result['status'], result['final']
    if result['error'] or status in BROKEN or (status and status >= 500):
        return 'broken'
    if status in BLOCKED:
        return 'blocked'
    if labelled:
        return 'ok'   # already marked "(… login required)" — known and accepted
    if final and LOGIN_URL_RE.search(final):
        return 'login'
    if final and previous_final:
        if registrable(urlparse(final).hostname) != registrable(urlparse(previous_final).hostname):
            return 'moved'
    elif final and not previous_final:
        src, dst = urlparse(url).hostname or '', urlparse(final).hostname or ''
        expected = next((v for k, v in EXPECTED_HOPS.items() if src.endswith(k)), None)
        if registrable(src) != registrable(dst) and (expected is None or (expected and expected not in dst)):
            return 'moved'
    return 'ok'


def run(use_baseline: bool = True, workers: int = 16) -> dict:
    session = requests.Session()
    session.headers.update(UA)
    pages = sitemap_pages(session)
    uses: dict[str, list[dict]] = {}
    with cf.ThreadPoolExecutor(8) as ex:
        for found in ex.map(lambda p: harvest(session, p), pages):
            for link in found:
                uses.setdefault(link['url'], []).append(link)

    baseline = json.loads(BASELINE.read_text()) if use_baseline and BASELINE.exists() else {}
    ignore = load_ignore()
    uses = {u: v for u, v in uses.items() if not u.startswith(ignore)}
    with cf.ThreadPoolExecutor(workers) as ex:
        results = dict(zip(uses, ex.map(probe, uses)))

    rows = []
    for url, res in results.items():
        labelled = all(u['labelled'] for u in uses[url])
        kind = classify(url, res, labelled, baseline.get(url))
        rows.append({'url': url, 'kind': kind, **res,
                     'pages': sorted({u['page'].replace(site(), '') for u in uses[url]}),
                     'text': uses[url][0]['text']})
    if use_baseline:
        BASELINE.parent.mkdir(parents=True, exist_ok=True)
        BASELINE.write_text(json.dumps(
            {r['url']: r['final'] for r in sorted(rows, key=lambda r: r['url']) if r['final']},
            indent=1) + '\n')
    return {'pages': len(pages), 'links': len(rows), 'rows': rows}


def render(report: dict) -> str:
    rows = report['rows']
    counts = {k: sum(1 for r in rows if r['kind'] == k) for k in ('broken', 'moved', 'login', 'blocked', 'ok')}
    lines = [f"{report['links']} unique links on {report['pages']} pages: "
             f"**{counts['broken']} broken**, **{counts['moved']} moved domain**, "
             f"**{counts['login']} unlabelled login**, {counts['blocked']} bot-blocked (unverified), "
             f"{counts['ok']} ok.", '']
    titles = {'broken': 'Broken', 'moved': 'Now on a different domain — check it is still the right content',
              'login': 'Behind a login (add "(… login required)" or replace)'}
    for kind, title in titles.items():
        hit = [r for r in rows if r['kind'] == kind]
        if not hit:
            continue
        lines += [f'### {title}', '', '| Link | Result | Used on |', '|---|---|---|']
        for r in sorted(hit, key=lambda r: r['pages']):
            result = r['error'] or (f"{r['status']} → {r['final']}" if r['final'] != r['url'] else str(r['status']))
            lines.append(f"| [{r['text'] or r['url']}]({r['url']}) | {result} | "
                         + ', '.join(f'`{p}`' for p in r['pages'][:3]) + ' |')
        lines.append('')
    blocked = [r for r in rows if r['kind'] == 'blocked']
    if blocked:
        lines += ['<details><summary>Bot-blocked (not checked)</summary>', '']
        lines += [f"- {r['url']} ({r['status']})" for r in blocked]
        lines += ['', '</details>', '']
    return '\n'.join(lines)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--no-baseline', action='store_true')
    args = ap.parse_args()
    print(render(run(use_baseline=not args.no_baseline)))
    return 0


if __name__ == '__main__':
    sys.exit(main())
