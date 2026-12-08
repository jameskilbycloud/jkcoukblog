#!/usr/bin/env python3
"""Monthly SEO + analytics report: Google Search Console next to Plausible.

Writes docs/seo/monthly/<YYYY-MM>.md for one calendar month (default: last
month), compared with the month before, and appends the headline numbers to
data/seo-monthly.json so each report carries a 12-month trend. Run by
.github/workflows/monthly-seo-report.yml on the 5th (GSC data lags 2–3 days).

Sources:
  * GSC Search Analytics (sc-domain property, service-account key at
    GSC_SA_KEY or ~/.config/gsc/sa.json) — totals, pages, queries.
  * GSC URL Inspection of the sitemap (--inspect) — index coverage counts.
  * Plausible via the dashboard share link (PLAUSIBLE_SHARE_LINK or
    PLAUSIBLE_SHARE_AUTH) — visitors, pages, sources, the "404" goal.

The repo is public: the report holds aggregates and the top few queries
(as the hand-written audits in docs/seo/ do), never the raw API dumps.

    python3 scripts/monthly_seo_report.py [--month 2026-11] [--inspect]
"""

from __future__ import annotations

import argparse
import calendar
import json
import os
import re
import sys
from datetime import date, timedelta
from pathlib import Path

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

from config import Config
import fetch_gsc

REPO = Path(__file__).resolve().parents[1]
OUT_DIR = REPO / 'docs' / 'seo' / 'monthly'
HISTORY = REPO / 'data' / 'seo-monthly.json'
SITE = 'sc-domain:' + Config.TARGET_DOMAIN.split('://', 1)[-1].rstrip('/')
# The Plausible proxy forwarded the Worker's IP, not the visitor's, until
# PR #259 deployed on 2026-12-08: visitor/country numbers before that are
# not comparable. Pageviews and referrers were fine.
PLAUSIBLE_IP_FIX = date(2026, 12, 8)
TIMEOUT = 30

HTTP = requests.Session()
HTTP.mount('https://', HTTPAdapter(max_retries=Retry(
    total=4, backoff_factor=1, status_forcelist=(429, 500, 502, 503, 504), allowed_methods=None)))


# ── helpers ──────────────────────────────────────────────────────────────────

def month_range(ym: str) -> tuple[date, date]:
    y, m = map(int, ym.split('-'))
    return date(y, m, 1), date(y, m, calendar.monthrange(y, m)[1])


def prev_month(ym: str) -> str:
    start, _ = month_range(ym)
    return (start - timedelta(days=1)).strftime('%Y-%m')


def short(url: str) -> str:
    return re.sub(r'^https?://[^/]+', '', url) or '/'


def pct(new, old) -> str:
    if not old:
        return '—'
    return f'{(new - old) / old * 100:+.0f}%'


def fmt(n, digits=0) -> str:
    return f'{n:,.{digits}f}'


# ── Google Search Console ────────────────────────────────────────────────────

def gsc_query(service, start, end, dims, limit=25000):
    body = {'startDate': str(start), 'endDate': str(end), 'rowLimit': limit, 'dataState': 'final'}
    if dims:
        body['dimensions'] = dims
    return service.searchanalytics().query(siteUrl=SITE, body=body).execute(num_retries=4).get('rows', [])


def gsc_month(service, ym):
    start, end = month_range(ym)
    total = (gsc_query(service, start, end, []) or [{}])[0]
    return {
        'clicks': int(total.get('clicks', 0)),
        'impressions': int(total.get('impressions', 0)),
        'ctr': total.get('ctr', 0.0),
        'position': total.get('position', 0.0),
        'pages': {short(r['keys'][0]): r for r in gsc_query(service, start, end, ['page'])},
        'queries': gsc_query(service, start, end, ['query'], 10),
    }


def index_coverage(service):
    urls = fetch_gsc.fetch_sitemap_urls(f'{Config.TARGET_DOMAIN.rstrip("/")}/sitemap.xml', HTTP)
    inspections, quota_hit = fetch_gsc.inspect_all(service, SITE, urls)
    agg = fetch_gsc.aggregate_inspections(inspections)
    return {'sitemap_urls': len(urls), 'inspected': len(inspections), 'quota_hit': quota_hit,
            'counts': agg['coverageStateCounts'],
            'problems': [(short(p['url']), p['coverageState']) for p in agg['problemUrls']]}


# ── Plausible ────────────────────────────────────────────────────────────────

def plausible_auth() -> str | None:
    if os.environ.get('PLAUSIBLE_SHARE_AUTH'):
        return os.environ['PLAUSIBLE_SHARE_AUTH']
    m = re.search(r'auth=([A-Za-z0-9_-]+)', os.environ.get('PLAUSIBLE_SHARE_LINK', ''))
    return m.group(1) if m else None


def plausible_month(ym, auth):
    start, end = month_range(ym)
    base = f'https://{Config.PLAUSIBLE_URL}/api/stats/{Config.get_plausible_domain()}'

    def get(endpoint, **params):
        params.update(period='custom', **{'from': str(start), 'to': str(end)}, auth=auth)
        r = HTTP.get(f'{base}/{endpoint}', params=params, timeout=TIMEOUT)
        r.raise_for_status()
        return r.json()

    stats = {s['name']: s['value'] for s in get('top-stats').get('top_stats', [])}
    goal_404 = json.dumps([['is', 'event:goal', ['404']]])
    return {
        'visitors': stats.get('Unique visitors', 0),
        'pageviews': stats.get('Total pageviews', 0),
        'bounce_rate': stats.get('Bounce rate'),
        'visit_duration': stats.get('Visit duration'),
        'pages': get('pages', limit=10).get('results', []),
        'sources': get('sources', limit=8).get('results', []),
        'countries': get('countries', limit=5).get('results', []),
        'missing': get('pages', limit=10, filters=goal_404).get('results', []),
    }


# ── report ───────────────────────────────────────────────────────────────────

def render(ym, cur, prev, pl, pl_prev, coverage, history, links_md=None) -> str:
    start, end = month_range(ym)
    L = [f'# SEO & analytics report: {start:%B %Y}', '',
         f'Generated by `scripts/monthly_seo_report.py`. Compared with {month_range(prev_month(ym))[0]:%B %Y}. '
         'Search data is Google Search Console (final data); traffic is Plausible.', '']

    L += ['## Search (Google Search Console)', '',
          '| Metric | This month | Last month | Change |', '|---|---|---|---|',
          f"| Clicks | {fmt(cur['clicks'])} | {fmt(prev['clicks'])} | {pct(cur['clicks'], prev['clicks'])} |",
          f"| Impressions | {fmt(cur['impressions'])} | {fmt(prev['impressions'])} | {pct(cur['impressions'], prev['impressions'])} |",
          f"| CTR | {cur['ctr']:.1%} | {prev['ctr']:.1%} | |",
          f"| Avg position | {cur['position']:.1f} | {prev['position']:.1f} | |", '']

    rows = []
    for page, r in cur['pages'].items():
        p = prev['pages'].get(page, {})
        rows.append((page, r, p))
    top = sorted(rows, key=lambda x: -x[1]['clicks'])[:10]
    L += ['### Top pages by clicks', '', '| Page | Clicks | Impr | Pos | Δ impr |', '|---|---|---|---|---|']
    L += [f"| `{pg}` | {int(r['clicks'])} | {fmt(r['impressions'])} | {r['position']:.1f} | "
          f"{pct(r['impressions'], p.get('impressions', 0))} |" for pg, r, p in top]

    movers = sorted(rows, key=lambda x: x[1]['impressions'] - x[2].get('impressions', 0))
    falling = [m for m in movers[:5] if m[1]['impressions'] < m[2].get('impressions', 0)]
    rising = [m for m in movers[::-1][:5] if m[1]['impressions'] > m[2].get('impressions', 0)]
    lost = [(pg, p) for pg, p in prev['pages'].items() if pg not in cur['pages'] and p['impressions'] >= 50]
    L += ['', '### Movers (impressions)', '']
    L += [f"- ▲ `{pg}` {fmt(p.get('impressions', 0))} → {fmt(r['impressions'])} (pos {r['position']:.1f})" for pg, r, p in rising]
    L += [f"- ▼ `{pg}` {fmt(p.get('impressions', 0))} → {fmt(r['impressions'])} "
          f"(pos {p.get('position', 0):.1f} → {r['position']:.1f})" for pg, r, p in falling]
    L += [f"- ✕ `{pg}` had {fmt(p['impressions'])} impressions last month, none this month" for pg, p in lost[:5]]

    opps = sorted([(pg, r) for pg, r, _ in rows if r['impressions'] >= 200 and r['clicks'] == 0],
                  key=lambda x: -x[1]['impressions'])[:8]
    if opps:
        L += ['', '### Impressions without clicks (title/description candidates)', '',
              '| Page | Impr | Pos |', '|---|---|---|']
        L += [f"| `{pg}` | {fmt(r['impressions'])} | {r['position']:.1f} |" for pg, r in opps]

    if cur['queries']:
        L += ['', '### Top queries', '', '| Query | Clicks | Impr | Pos |', '|---|---|---|---|']
        L += [f"| {r['keys'][0]} | {int(r['clicks'])} | {fmt(r['impressions'])} | {r['position']:.1f} |"
              for r in cur['queries']]

    if coverage:
        indexed = coverage['counts'].get('Submitted and indexed', 0)
        L += ['', '## Index coverage (URL Inspection, at report time)', '',
              f"**{indexed} of {coverage['sitemap_urls']}** sitemap URLs indexed"
              + (' (inspection stopped early: quota)' if coverage['quota_hit'] else '') + '.', '']
        L += [f'- {state}: {n}' for state, n in coverage['counts'].items()]
        if coverage['problems']:
            L += ['', '<details><summary>Not indexed</summary>', '']
            L += [f'- `{u}` — {s}' for u, s in coverage['problems']]
            L += ['', '</details>']

    if pl:
        L += ['', '## Traffic (Plausible)', '']
        if end < PLAUSIBLE_IP_FIX:
            L += ['> Visitor and country numbers before 2026-12-08 are unreliable (proxy IP bug, fixed in #259). '
                  'Pageviews and sources are fine.', '']
        L += ['| Metric | This month | Last month | Change |', '|---|---|---|---|',
              f"| Pageviews | {fmt(pl['pageviews'])} | {fmt(pl_prev.get('pageviews', 0))} | {pct(pl['pageviews'], pl_prev.get('pageviews', 0))} |",
              f"| Visitors | {fmt(pl['visitors'])} | {fmt(pl_prev.get('visitors', 0))} | {pct(pl['visitors'], pl_prev.get('visitors', 0))} |",
              f"| Bounce rate | {pl['bounce_rate']}% | {pl_prev.get('bounce_rate', '—')}% | |",
              f"| Visit duration | {pl['visit_duration']}s | {pl_prev.get('visit_duration', '—')}s | |", '']
        google = next((s['visitors'] for s in pl['sources'] if s['name'] == 'Google'), 0)
        L += [f"Google visitors in Plausible: **{google}** vs **{cur['clicks']}** GSC clicks "
              '(they should track each other; a big gap means tracking or attribution trouble).', '']
        L += ['**Top pages:** ' + ', '.join(f"`{p['name']}` ({p['visitors']})" for p in pl['pages']), '',
              '**Sources:** ' + ', '.join(f"{s['name']} ({s['visitors']})" for s in pl['sources']), '',
              '**Countries:** ' + ', '.join(f"{c['name']} ({c['visitors']})" for c in pl['countries']), '']
        if pl['missing']:
            L += ['### Missing URLs visitors hit (404 goal)', '',
                  'Run `scripts/report_404s.py --period 30d` for redirect suggestions.', '']
            L += [f"- `{m['name']}` — {m['visitors']} visitor(s)" for m in pl['missing']]

    if links_md:
        L += ['', '## Link health (body links, live site, at report time)', '', links_md]

    months = sorted(history)[-12:]
    if len(months) > 1:
        L += ['', '## 12-month trend', '', '| Month | Clicks | Impr | Pos | Indexed | Pageviews |',
              '|---|---|---|---|---|---|']
        for m in months:
            h = history[m]
            L.append(f"| {m} | {fmt(h.get('clicks', 0))} | {fmt(h.get('impressions', 0))} | "
                     f"{h.get('position', 0):.1f} | {h['indexed'] if h.get('indexed') is not None else '—'} | {fmt(h['pageviews']) if h.get('pageviews') is not None else '—'} |")
    return '\n'.join(L) + '\n'


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--month', default=(date.today().replace(day=1) - timedelta(days=1)).strftime('%Y-%m'))
    ap.add_argument('--inspect', action='store_true', help='URL-inspect the sitemap for index coverage (~1 req/s)')
    ap.add_argument('--links', action='store_true', help='check every body link (scripts/check_links.py) and add a Link health section')
    ap.add_argument('--backfill', type=int, default=0, metavar='N',
                    help='also record the N months before --month in the history (no report files)')
    ap.add_argument('--key', type=Path, default=Path(os.environ.get('GSC_SA_KEY', fetch_gsc.DEFAULT_KEY_PATH)))
    args = ap.parse_args()

    service = fetch_gsc.build_service(args.key)
    ym, pm = args.month, prev_month(args.month)
    cur, prev = gsc_month(service, ym), gsc_month(service, pm)
    coverage = index_coverage(service) if args.inspect else None

    auth = plausible_auth()
    pl = pl_prev = None
    if auth:
        pl, pl_prev = plausible_month(ym, auth), plausible_month(pm, auth)
    else:
        print('⚠️  No Plausible share link — traffic section skipped', file=sys.stderr)

    history = json.loads(HISTORY.read_text()) if HISTORY.exists() else {}
    back = pm
    for _ in range(args.backfill):
        if back not in history:
            g = gsc_month(service, back)
            p_ = plausible_month(back, auth) if auth else None
            history[back] = {'clicks': g['clicks'], 'impressions': g['impressions'],
                             'ctr': round(g['ctr'], 4), 'position': round(g['position'], 2),
                             'indexed': None, 'pageviews': p_['pageviews'] if p_ else None,
                             'visitors': p_['visitors'] if p_ else None}
        back = prev_month(back)
    history[ym] = {
        'clicks': cur['clicks'], 'impressions': cur['impressions'],
        'ctr': round(cur['ctr'], 4), 'position': round(cur['position'], 2),
        'indexed': coverage['counts'].get('Submitted and indexed') if coverage else history.get(ym, {}).get('indexed'),
        'pageviews': pl['pageviews'] if pl else None,
        'visitors': pl['visitors'] if pl else None,
    }
    history = dict(sorted(history.items()))
    HISTORY.parent.mkdir(parents=True, exist_ok=True)
    HISTORY.write_text(json.dumps(history, indent=1) + '\n')

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    out = OUT_DIR / f'{ym}.md'
    links_md = None
    if args.links:
        import check_links
        links_md = check_links.render(check_links.run())
    out.write_text(render(ym, cur, prev, pl, pl_prev or {}, coverage, history, links_md), encoding='utf-8')
    print(f'✅ Wrote {out}')
    return 0


if __name__ == '__main__':
    sys.exit(main())
