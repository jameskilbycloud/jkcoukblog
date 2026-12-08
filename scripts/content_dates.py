#!/usr/bin/env python3
"""Only move a page's "last modified" date when its text really changed.

WordPress bumps a post's modified date on *any* save, including bulk API
sweeps that only touch links or fix a typo (e.g. dozens of posts share
2026-12-05 10:26 and 2026-11-16 23:12). Those dates flow into the sitemap
<lastmod>, JSON-LD dateModified, article:modified_time / og:updated_time and
the byline <time class="updated">. Google's guidance is that lastmod should
reflect significant changes; when every sweep bumps it, Google learns to
ignore it.

This pass keeps a ledger, url → {effective date, paragraph hashes}, and
before the sitemap is built it pins each page's modified dates to the
ledger date unless the text changed substantively since that date (see
is_substantive). The comparison is cumulative against the paragraphs stored
when the date last moved, so many small edits eventually add up to a bump.

Storage: the ledger is published with the site (LEDGER_NAME at the root).
Every build starts with the previous site extracted into ./public (even
full deploys, which only clear Actions caches), so it is read from there
and written into the new output — no extra commit to main, and nothing for
prepare_output.sh's `git reset --hard` to clobber.

Bootstrap: a URL missing from the ledger takes its date from SEED_PATH when
present (written once by scripts/bootstrap_content_dates.py from WordPress
revision history), otherwise from the page as WordPress rendered it.

Runs in wp_to_static_generator.generate_static_site(), right before
create_sitemap(), on the pre-transform HTML.
"""

from __future__ import annotations

import hashlib
import json
import math
import re
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

from bs4 import BeautifulSoup

LEDGER_NAME = 'content-dates.json'
SEED_PATH = Path(__file__).resolve().parents[1] / 'data' / 'content-dates-seed.json'

# Text-bearing blocks inside the post body. Text only — markup, link
# targets and image changes don't count as a content change.
BLOCK_TAGS = ('p', 'li', 'h2', 'h3', 'h4', 'h5', 'h6', 'pre', 'td', 'th',
              'figcaption', 'blockquote', 'dt', 'dd')

# A change is substantive when at least this many paragraphs were added,
# removed or rewritten, or this share of the stored paragraphs — whichever
# is larger. A typo or link sweep touches one or two; a refresh adds a
# section.
MIN_CHANGED_PARAGRAPHS = 3
MIN_CHANGED_SHARE = 0.10

_ARTICLE_OR_PAGE = re.compile(r'(Article|WebPage|ProfilePage)$')
_SKIP_PATH = re.compile(r'^/$|^/(category|tag|page|author)/|/page/\d+/$')


def _normalise(text: str) -> str:
    return re.sub(r'\s+', ' ', text.replace('\xa0', ' ')).strip()


def paragraph_hashes(root) -> list[str]:
    """Short hashes of each non-empty text block under root, in order."""
    out = []
    for el in root.find_all(BLOCK_TAGS):
        text = _normalise(el.get_text(' '))
        if text:
            out.append(hashlib.blake2b(text.encode(), digest_size=6).hexdigest())
    return out


def paragraph_hashes_from_html(html: str) -> list[str]:
    return paragraph_hashes(BeautifulSoup(html or '', 'html.parser'))


def changed_paragraphs(old: list[str], new: list[str]) -> int:
    a, b = Counter(old), Counter(new)
    return max(sum((b - a).values()), sum((a - b).values()))


def is_substantive(old: list[str], new: list[str]) -> bool:
    threshold = max(MIN_CHANGED_PARAGRAPHS, math.ceil(MIN_CHANGED_SHARE * len(old)))
    return changed_paragraphs(old, new) >= threshold


def _parse(value) -> datetime | None:
    if not value:
        return None
    try:
        dt = datetime.fromisoformat(str(value).strip().replace('Z', '+00:00'))
    except ValueError:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def _iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).isoformat(timespec='seconds')


def _ld_nodes(soup):
    """(script tag, parsed data, list of dict nodes) for each JSON-LD block."""
    for script in soup.find_all('script', type='application/ld+json'):
        try:
            data = json.loads(script.string or '')
        except (json.JSONDecodeError, TypeError):
            continue
        if isinstance(data, dict):
            nodes = data.get('@graph', [data])
        elif isinstance(data, list):
            nodes = data
        else:
            continue
        yield script, data, [n for n in nodes if isinstance(n, dict)]


def _types(node) -> list[str]:
    t = node.get('@type', '')
    return [t] if isinstance(t, str) else [str(x) for x in t] if isinstance(t, list) else []


def _own_updated_time(soup):
    """The page's own byline <time class="updated">, not a related-post card's."""
    for t in soup.find_all('time', class_='updated'):
        if not t.find_parent(class_='loop-entry'):
            return t
    return None


def page_modified(soup) -> datetime | None:
    """The latest modified date WordPress put on the page."""
    found = []
    for prop in ('article:modified_time', 'og:updated_time'):
        tag = soup.find('meta', attrs={'property': prop})
        found.append(_parse(tag.get('content')) if tag else None)
    for _, _, nodes in _ld_nodes(soup):
        for n in nodes:
            if any(_ARTICLE_OR_PAGE.search(t) for t in _types(n)):
                found.append(_parse(n.get('dateModified')))
    t = _own_updated_time(soup)
    if t:
        found.append(_parse(t.get('datetime')))
    found = [d for d in found if d]
    return max(found) if found else None


def set_page_modified(soup, dt: datetime) -> bool:
    """Write dt into every modified-date field of the page. True if changed."""
    iso = _iso(dt)
    changed = False
    for prop in ('article:modified_time', 'og:updated_time'):
        tag = soup.find('meta', attrs={'property': prop})
        if tag and tag.get('content') != iso:
            tag['content'] = iso
            changed = True
    for script, data, nodes in _ld_nodes(soup):
        touched = False
        for n in nodes:
            if 'dateModified' in n and any(_ARTICLE_OR_PAGE.search(t) for t in _types(n)):
                if n['dateModified'] != iso:
                    n['dateModified'] = iso
                    touched = True
        if touched:
            script.string = json.dumps(data, ensure_ascii=False, separators=(',', ':'))
            changed = True
    t = _own_updated_time(soup)
    if t is not None and t.get('datetime') != iso:
        t['datetime'] = iso
        t.string = f'{dt:%B} {dt.day}, {dt.year}'
        changed = True
    return changed


def _url_path(output_dir: Path, html_file: Path) -> str:
    rel = html_file.relative_to(output_dir).as_posix()
    return '/' + rel[:-len('index.html')] if rel.endswith('index.html') else '/' + rel


def _load_json(path: Path) -> dict:
    try:
        data = json.loads(path.read_text(encoding='utf-8'))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


class ContentDateLedger:
    def __init__(self, output_dir, previous_dir='public', seed_path=SEED_PATH):
        self.output_dir = Path(output_dir)
        prev = _load_json(Path(previous_dir) / LEDGER_NAME)
        self.previous = prev.get('pages', {}) if isinstance(prev.get('pages'), dict) else {}
        self.seed = _load_json(Path(seed_path)) if seed_path else {}
        self.stats = Counter()

    def _effective(self, url: str, current: datetime, paras: list[str]):
        """(effective date, stored paragraphs) for one page."""
        entry = self.previous.get(url)
        if entry:
            stored = _parse(entry.get('date'))
            if stored and not is_substantive(entry.get('paras', []), paras):
                self.stats['held'] += 1
                # Never later than WordPress's own date.
                return min(stored, current), entry.get('paras', [])
            self.stats['moved'] += 1
            return current, paras
        seeded = _parse(self.seed.get(url))
        self.stats['new'] += 1
        if seeded and seeded < current:
            self.stats['seeded'] += 1
            return seeded, paras
        return current, paras

    def apply(self) -> dict:
        pages = {}
        for html_file in sorted(self.output_dir.rglob('index.html')):
            url = _url_path(self.output_dir, html_file)
            if _SKIP_PATH.search(url):
                continue
            html = html_file.read_text(encoding='utf-8', errors='ignore')
            if 'entry-content' not in html:
                continue
            soup = BeautifulSoup(html, 'html.parser')
            root = soup.select_one('.entry-content')
            current = page_modified(soup)
            if root is None or current is None:
                continue
            paras = paragraph_hashes(root)
            date, stored = self._effective(url, current, paras)
            if date != current and set_page_modified(soup, date):
                html_file.write_text(str(soup), encoding='utf-8')
                self.stats['rewritten'] += 1
            pages[url] = {'date': _iso(date), 'paras': stored}

        (self.output_dir / LEDGER_NAME).write_text(
            json.dumps({'version': 1, 'pages': pages}, separators=(',', ':')),
            encoding='utf-8')
        s = self.stats
        print(f"📅 Content dates: {len(pages)} pages — {s['held']} held, {s['moved']} moved, "
              f"{s['new']} new ({s['seeded']} from seed), {s['rewritten']} rewritten")
        return dict(s)


if __name__ == '__main__':
    import sys
    out = sys.argv[1] if len(sys.argv) > 1 else 'static-output'
    prev = sys.argv[2] if len(sys.argv) > 2 else 'public'
    ContentDateLedger(out, prev).apply()
