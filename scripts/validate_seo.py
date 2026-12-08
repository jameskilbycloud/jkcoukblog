#!/usr/bin/env python3
"""
SEO quality validator — runs at the end of the build, before deployment.

Catches the specific class of bugs that put pages into Google's
"Crawled — currently not indexed" bucket:

  - <title> chopped with a literal "..." (the bug that affected
    42 of 72 post pages until fix_seo_issues was repaired)
  - <title> / meta description missing or empty on post pages
  - <meta name="description"> chopped with a literal "..."
  - More than one <title> or <h1> tag
  - JSON-LD that can't be parsed
  - Canonical URL missing on post pages
  - noindex on a post, or on any page with Article JSON-LD that isn't in
    Config.NOINDEX_CONTENT_ALLOWLIST
  - Article author that isn't the site's #person entity; dates with no offset

Errors fail the build. Warnings show in the summary but don't fail.

Usage:
    python3 scripts/validate_seo.py [public_dir]
"""

import json
import sys
import re
import xml.etree.ElementTree as ET
from collections import defaultdict
from datetime import datetime
from pathlib import Path

from bs4 import BeautifulSoup

# config.py is the single source of truth for the live/WP hostnames used by
# the sitemap/robots/feed checks below.
sys.path.insert(0, str(Path(__file__).resolve().parent))
try:
    from config import Config
except ImportError:  # pragma: no cover - config.py always ships alongside
    Config = None


# ── thresholds ───────────────────────────────────────────────────────────────
# Tuned against the post-fix baseline. Tighten as content quality improves;
# every threshold should map to a documented Google quality signal, not just
# a personal preference.
TITLE_MIN_LEN          = 15    # under this is suspicious (auto-generated?)
# Google's SERP title pixel budget is ~580px, which works out to roughly
# 55-65 characters depending on character mix (i, l vs M, W). 65 is the
# pragmatic threshold — anything past gets display-truncated and Google
# may rewrite the title in SERPs, so the declared title is not what users
# actually see. Previous threshold (80) let titles slip through that were
# guaranteed to be rewritten. Warnings here are non-failing. The upper
# limits come from Config so the fixer and the validator agree.
TITLE_MAX_LEN          = getattr(Config, 'SEO_TITLE_MAX_CHARS', 60)
META_DESC_MIN_LEN      = 50    # under this is suspicious; the fixer targets Config.SEO_META_DESC_MIN_CHARS
META_DESC_MAX_LEN      = getattr(Config, 'SEO_META_DESC_MAX_CHARS', 160)
THIN_CONTENT_WORDS     = 150   # post pages under this are flagged warn

# Globs that we treat as post pages (the "Article" form factor) where
# canonical, description, h1, and JSON-LD are all required. Other pages
# (homepage, archive list pages, tag/category) get a looser check.
POST_PATH_RE = re.compile(r'/20\d{2}/\d{2}/[^/]+/index\.html$')

# Pages we deliberately skip — these are non-content artefacts.
SKIP_PATH_PARTS = (
    '/markdown/',  # plain-text mirrors
    '/api/',       # JSON endpoints
    '/changelog/', # auto-generated changelog
    '/feed/',      # RSS XML doesn't need SEO meta
)


class Issue:
    """An SEO problem discovered in a page. Severity decides build outcome."""

    __slots__ = ('severity', 'category', 'detail', 'path')

    def __init__(self, severity: str, category: str, detail: str, path: Path):
        assert severity in ('error', 'warning')
        self.severity = severity
        self.category = category
        self.detail = detail
        self.path = path

    def __str__(self) -> str:
        return f'{self.severity.upper():7}  {self.category:30}  {self.path}  — {self.detail}'


# Article-family @types that Google treats as an Article rich result, and the
# fields it requires on that node. The pipeline mutates JSON-LD in ~10 places
# with no semantic checking, so a node that *parses* but is missing headline /
# datePublished / author / image silently loses rich-result eligibility — the
# class of regression validate_seo previously couldn't see.
ARTICLE_TYPES = (
    'Article', 'BlogPosting', 'TechArticle', 'NewsArticle',
    'Report', 'ScholarlyArticle', 'AdvertiserContentArticle',
)
# headline + datePublished are the schema backbone — their absence means a real
# break (e.g. a pipeline pass stripped them), so fail the build. author + image
# are Google-*recommended* (not required) and legitimately absent on old
# imageless posts, so warn rather than block every future deploy.
ARTICLE_REQUIRED_ERROR = ('headline', 'datePublished')
ARTICLE_RECOMMENDED_WARN = ('author', 'image')

# ISO-8601 datetime without a UTC offset — Google asks for a timezone on
# Article dates, and a naive value disagrees with the offset-aware WebPage node.
NAIVE_DATETIME_RE = re.compile(r'^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(:\d{2}(\.\d+)?)?$')


def _node_types(node: dict) -> list:
    t = node.get('@type', '')
    if isinstance(t, str):
        return [t]
    if isinstance(t, (list, tuple)):
        return [str(x) for x in t]
    return []


def _article_nodes(ld_nodes: list) -> list:
    return [
        n for n in ld_nodes
        if isinstance(n, dict) and any(t in ARTICLE_TYPES for t in _node_types(n))
    ]


def _validate_article_jsonld(ld_nodes: list, html_path: Path) -> list:
    """Assert the post's Article-family JSON-LD node carries the fields Google
    requires for an Article rich result, and that references resolve."""
    issues = []
    articles = _article_nodes(ld_nodes)
    if not articles:
        issues.append(Issue('error', 'jsonld-article-missing',
                            'no Article/BlogPosting/TechArticle JSON-LD node on post page',
                            html_path))
        return issues

    ids = {n.get('@id') for n in ld_nodes if isinstance(n, dict) and n.get('@id')}

    for art in articles:
        atype = '/'.join(_node_types(art)) or 'Article'
        for field in ARTICLE_REQUIRED_ERROR:
            if art.get(field) in (None, '', [], {}):
                issues.append(Issue('error', 'jsonld-article-incomplete',
                                    f'{atype} JSON-LD missing required "{field}"', html_path))
        for field in ARTICLE_RECOMMENDED_WARN:
            if art.get(field) in (None, '', [], {}):
                issues.append(Issue('warning', 'jsonld-article-recommended',
                                    f'{atype} JSON-LD missing recommended "{field}"', html_path))
        # author may be inline or an @id reference into the same @graph.
        author = art.get('author')
        if isinstance(author, dict) and list(author.keys()) == ['@id'] and author['@id'] not in ids:
            issues.append(Issue('warning', 'jsonld-author-dangling',
                                f'{atype} author @id {author["@id"]!r} not defined in @graph',
                                html_path))
        node_id = art.get('@id', '')
        if node_id and not str(node_id).startswith('http'):
            issues.append(Issue('warning', 'jsonld-id-relative',
                                f'{atype} @id is not an absolute URL: {node_id!r}', html_path))
    return issues


def _validate_article_identity(articles: list, html_path: Path) -> list:
    """Checks for every indexable page with an Article node (posts AND hub
    pages such as /lab/, /vmc/, /evs/, About): the author must be the site's
    one Person entity, and dates must carry a UTC offset."""
    issues = []
    person_id = Config.TARGET_DOMAIN.rstrip('/') + '/#person' if Config else None
    for art in articles:
        atype = '/'.join(_node_types(art)) or 'Article'
        author = art.get('author')
        for a in (author if isinstance(author, list) else [author]):
            if person_id and isinstance(a, dict) and a.get('@id') and a['@id'] != person_id:
                issues.append(Issue('error', 'jsonld-author-not-person',
                                    f'{atype} author @id {a["@id"]!r} != {person_id!r} — splits the author entity',
                                    html_path))
        for field in ('datePublished', 'dateModified'):
            value = art.get(field)
            if isinstance(value, str) and NAIVE_DATETIME_RE.match(value):
                issues.append(Issue('warning', 'jsonld-date-no-offset',
                                    f'{atype} {field} {value!r} has no UTC offset', html_path))
    return issues


def _is_post_page(rel_path: str) -> bool:
    return bool(POST_PATH_RE.search(rel_path))


def _skipped(rel_path: str) -> bool:
    return any(part in rel_path for part in SKIP_PATH_PARTS)


def validate_page(html_path: Path, public_dir: Path) -> list:
    """Audit a single HTML file. Returns a list of Issue."""
    rel = '/' + str(html_path.relative_to(public_dir)).replace('\\', '/')
    if _skipped(rel):
        return []

    try:
        soup = BeautifulSoup(html_path.read_text(encoding='utf-8'), 'html.parser')
    except Exception as exc:
        return [Issue('error', 'parse-failure', f'BeautifulSoup raised {exc!r}', html_path)]

    issues = []
    is_post = _is_post_page(rel)

    # ── <title> ──────────────────────────────────────────────────────────────
    # SVG icons embed their own <title> tags for accessibility; only count
    # the document-level <title> inside <head>.
    titles = (
        soup.head.find_all('title', recursive=False)
        if soup.head else []
    )
    if not titles:
        issues.append(Issue('error', 'title-missing', 'no <title> tag in <head>', html_path))
    else:
        if len(titles) > 1:
            issues.append(Issue('error', 'title-duplicate',
                                f'page has {len(titles)} <title> tags', html_path))
        title_text = (titles[0].get_text() or '').strip()
        if not title_text:
            issues.append(Issue('error', 'title-empty', 'title is empty', html_path))
        else:
            if title_text.endswith('...'):
                issues.append(Issue('error', 'title-truncated-ellipsis',
                                    f'title literally ends in "..." — Google reads this as broken content. Source: {title_text!r}',
                                    html_path))
            if len(title_text) < TITLE_MIN_LEN:
                issues.append(Issue('warning', 'title-too-short',
                                    f'len={len(title_text)} (<{TITLE_MIN_LEN}): {title_text!r}',
                                    html_path))
            if len(title_text) > TITLE_MAX_LEN:
                issues.append(Issue('warning', 'title-too-long',
                                    f'len={len(title_text)} (>{TITLE_MAX_LEN}); Google will display-truncate',
                                    html_path))

    # ── <meta name="description"> ─────────────────────────────────────────────
    meta = soup.find('meta', attrs={'name': 'description'})
    if meta is None:
        # Description is critical for post pages; optional elsewhere.
        sev = 'error' if is_post else 'warning'
        issues.append(Issue(sev, 'meta-description-missing',
                            'no <meta name="description"> tag', html_path))
    else:
        desc = (meta.get('content') or '').strip()
        if not desc:
            issues.append(Issue('error', 'meta-description-empty',
                                'description attribute is empty', html_path))
        else:
            if desc.endswith('...'):
                issues.append(Issue('error', 'meta-description-truncated-ellipsis',
                                    f'description literally ends in "..." — looks auto-truncated. Source: {desc!r}',
                                    html_path))
            if len(desc) < META_DESC_MIN_LEN:
                issues.append(Issue('warning', 'meta-description-too-short',
                                    f'len={len(desc)} (<{META_DESC_MIN_LEN})', html_path))
            if len(desc) > META_DESC_MAX_LEN:
                issues.append(Issue('warning', 'meta-description-too-long',
                                    f'len={len(desc)} (>{META_DESC_MAX_LEN})', html_path))

    # ── canonical URL ────────────────────────────────────────────────────────
    canonical = soup.find('link', rel='canonical')
    if canonical is None and is_post:
        issues.append(Issue('error', 'canonical-missing',
                            'post page has no <link rel="canonical">', html_path))
    elif canonical is not None and Config is not None:
        # Presence isn't enough — a canonical on the wrong host (e.g. the
        # pages.dev preview or the WP host) or pointing at a different page
        # silently de-indexes the page or hands ranking to the wrong URL, and
        # the old check couldn't see either.
        href = (canonical.get('href') or '').strip()
        target = Config.TARGET_DOMAIN.rstrip('/')
        if href and href != target and not href.startswith(target + '/'):
            issues.append(Issue('error', 'canonical-wrong-host',
                                f'canonical not on {target}: {href}', html_path))
        elif is_post and href:
            # A /YYYY/MM/slug/ post must canonicalise to its own pretty URL.
            expected = (target + rel)
            if expected.endswith('index.html'):
                expected = expected[:-len('index.html')]
            if href.rstrip('/') != expected.rstrip('/'):
                issues.append(Issue('error', 'canonical-not-self',
                                    f'post canonical {href!r} != self URL {expected!r}', html_path))

    # ── h1 ───────────────────────────────────────────────────────────────────
    h1s = soup.find_all('h1')
    if is_post:
        if not h1s:
            issues.append(Issue('error', 'h1-missing', 'post page has no <h1>', html_path))
        elif len(h1s) > 1:
            issues.append(Issue('error', 'h1-duplicate',
                                f'post page has {len(h1s)} <h1> tags', html_path))

    # ── JSON-LD parseability + semantic required-fields ──────────────────────
    ld_nodes = []
    for script in soup.find_all('script', type='application/ld+json'):
        try:
            data = json.loads(script.string or '')
        except Exception as exc:
            issues.append(Issue('error', 'jsonld-parse-error',
                                f'JSON-LD block failed to parse: {exc}', html_path))
            break  # one bad block is enough to surface
        else:
            if isinstance(data, dict):
                ld_nodes.extend(data.get('@graph', [data]))
            elif isinstance(data, list):
                ld_nodes.extend(data)
    else:
        # No parse error — check that post pages carry a complete Article node.
        if is_post:
            issues.extend(_validate_article_jsonld(ld_nodes, html_path))

    articles = _article_nodes(ld_nodes)

    # ── robots noindex on a post or other content page ───────────────────────
    robots = soup.find('meta', attrs={'name': 'robots'})
    robots_content = (robots.get('content') or '').lower() if robots else ''
    noindex = 'noindex' in robots_content
    if noindex and is_post:
        issues.append(Issue('error', 'noindex-on-post',
                            f'robots="{robots_content}" on a post page — page will not be indexed',
                            html_path))
    elif noindex and (articles or any(isinstance(n, dict) and 'ProfilePage' in _node_types(n) for n in ld_nodes)):
        # A non-post page with Article schema is a content page (hub, About —
        # About is a ProfilePage, see fix_seo_issues.fix_about_profilepage).
        # Noindexing one must be a listed decision, not a config typo.
        page_path = rel[:-len('index.html')] if rel.endswith('/index.html') else rel
        allow = getattr(Config, 'NOINDEX_CONTENT_ALLOWLIST', ()) if Config else ()
        if page_path not in allow:
            issues.append(Issue('error', 'noindex-on-article',
                                f'robots="{robots_content}" on a page with Article JSON-LD; '
                                f'add {page_path!r} to Config.NOINDEX_CONTENT_ALLOWLIST if intended',
                                html_path))

    if articles and not noindex:
        issues.extend(_validate_article_identity(articles, html_path))

    # ── og:title / og:description / og:image ─────────────────────────────────
    # These power social-share previews. Missing them is a warn, not an error.
    if is_post:
        for og_key in ('og:title', 'og:description', 'og:image'):
            if not soup.find('meta', attrs={'property': og_key}):
                issues.append(Issue('warning', 'og-tag-missing',
                                    f'no <meta property="{og_key}">', html_path))

    # ── thin content ─────────────────────────────────────────────────────────
    if is_post:
        article = soup.find('article') or soup.find('main')
        if article:
            body_text = article.get_text(' ', strip=True)
            word_count = len(body_text.split())
            if word_count < THIN_CONTENT_WORDS:
                issues.append(Issue('warning', 'thin-content',
                                    f'~{word_count} words in <article> (<{THIN_CONTENT_WORDS}) — Google may treat as low-value',
                                    html_path))

    # ── image alt text on indexable content pages ───────────────────────────
    # fix_seo_issues no longer invents alt text from filenames; it leaves
    # alt="". These warnings are the running to-do list for writing real alt
    # text in the WordPress Media Library.
    if (is_post or articles) and not noindex:
        issues.extend(_validate_image_alt(soup, html_path))

    return issues


# Camera / screenshot / hash-style alt text: a filename, not a description.
FILENAME_ALT_RE = re.compile(
    r'^(img|dsc|dscn|pxl|image|photo|screenshot|screen shot|capture)[\s_-]*\d'
    r'|^[0-9a-f]{12,}$'
    r'|\.(png|jpe?g|gif|webp|avif)$',
    re.IGNORECASE,
)


def _validate_image_alt(soup, html_path: Path) -> list:
    content = soup.find('article') or soup.find('main')
    if not content:
        return []
    missing, filename_like = [], []
    for img in content.find_all('img'):
        src = img.get('src') or img.get('data-src') or ''
        if src.startswith('data:'):
            continue
        alt = (img.get('alt') or '').strip()
        name = src.rsplit('/', 1)[-1]
        if not alt:
            missing.append(name)
        elif FILENAME_ALT_RE.search(alt):
            filename_like.append(f'{name} ({alt!r})')
    issues = []
    if missing:
        issues.append(Issue('warning', 'img-alt-missing',
                            f'{len(missing)} image(s) with empty alt: {", ".join(missing[:5])}',
                            html_path))
    if filename_like:
        issues.append(Issue('warning', 'img-alt-filename',
                            f'{len(filename_like)} image(s) with filename-style alt: '
                            f'{", ".join(filename_like[:5])}',
                            html_path))
    return issues


# The new sitemap may not lose more than this share of the previous build's
# page URLs. A bigger drop means discovery silently missed content (e.g. a
# WordPress API error), not that posts were really deleted.
SITEMAP_MAX_SHRINK = 0.10


def _check_sitemap_shrink(page_locs, baseline_sitemap, sm_ns, sitemap) -> list:
    if not baseline_sitemap or not Path(baseline_sitemap).is_file():
        return []
    try:
        base_root = ET.fromstring(Path(baseline_sitemap).read_text(encoding='utf-8', errors='ignore'))
    except ET.ParseError:
        return []
    base_locs = {e.text.strip() for e in base_root.iter(f'{{{sm_ns}}}loc') if e.text}
    if not base_locs:
        return []
    lost = base_locs - set(page_locs)
    if len(lost) / len(base_locs) > SITEMAP_MAX_SHRINK:
        sample = ', '.join(sorted(lost)[:5])
        return [Issue('error', 'sitemap-shrunk',
                      f'{len(lost)} of {len(base_locs)} URLs from the previous sitemap are gone '
                      f'(>{SITEMAP_MAX_SHRINK:.0%}): {sample}', sitemap)]
    return []


def validate_site_artifacts(public_dir: Path, baseline_sitemap: Path | None = None) -> list:
    """Validate sitemap.xml, robots.txt and the RSS feed — site-wide artifacts
    that nothing else in the pipeline checks. A sitemap that lost half its URLs,
    gained a wrong-host <loc>, referenced a 404, or shipped a future <lastmod>
    would otherwise sail through the entire build.
    """
    if Config is None:
        return [Issue('warning', 'config-unavailable',
                      'config.py not importable — skipping sitemap/robots/feed checks',
                      public_dir)]

    issues = []
    target = Config.TARGET_DOMAIN.rstrip('/')
    wp_host = Config.WP_URL.replace('https://', '').replace('http://', '').split('/')[0]
    today = datetime.now().date()

    # ── sitemap.xml ──────────────────────────────────────────────────────────
    sitemap = public_dir / 'sitemap.xml'
    if not sitemap.exists():
        issues.append(Issue('error', 'sitemap-missing', 'public/sitemap.xml not found', sitemap))
    else:
        try:
            root = ET.fromstring(sitemap.read_text(encoding='utf-8', errors='ignore'))
        except ET.ParseError as exc:
            issues.append(Issue('error', 'sitemap-parse-error',
                                f'sitemap.xml is not valid XML: {exc}', sitemap))
            root = None
        if root is not None:
            # Page URLs (<url><loc>) and image-sitemap URLs (<image:image>
            # <image:loc>) live in different namespaces — keep them apart so an
            # image is never validated as if it were a crawlable page.
            sm_ns = 'http://www.sitemaps.org/schemas/sitemap/0.9'
            img_ns = 'http://www.google.com/schemas/sitemap-image/1.1'
            page_locs = [e.text.strip() for e in root.iter(f'{{{sm_ns}}}loc') if e.text]
            image_locs = [e.text.strip() for e in root.iter(f'{{{img_ns}}}loc') if e.text]
            if not page_locs:
                issues.append(Issue('error', 'sitemap-empty',
                                    'sitemap.xml has zero page <loc> entries', sitemap))
            issues.extend(_check_sitemap_shrink(page_locs, baseline_sitemap, sm_ns, sitemap))

            def _on_host(u):  # host + scheme check
                return u == target or u.startswith(target + '/')

            def _exists(u):   # does the URL map to a file under public/?
                rel = u[len(target):].lstrip('/')
                if rel == '' or u.endswith('/'):
                    return (public_dir / rel / 'index.html').exists()
                return (public_dir / rel).exists()

            for u in page_locs:
                if not _on_host(u):
                    issues.append(Issue('error', 'sitemap-wrong-host',
                                        f'page <loc> not on {target}: {u}', sitemap))
                elif not _exists(u):
                    issues.append(Issue('error', 'sitemap-url-404',
                                        f'page <loc> has no file on disk: {u}', sitemap))
                if wp_host in u:
                    issues.append(Issue('error', 'sitemap-wp-host-leak',
                                        f'page <loc> references the WordPress host: {u}', sitemap))

            for u in image_locs:
                if not _on_host(u):
                    issues.append(Issue('error', 'sitemap-image-wrong-host',
                                        f'image <loc> not on {target}: {u}', sitemap))
                elif not _exists(u):
                    # Image sitemap pointing at a missing file is a real but
                    # low-severity issue (broken image-search entry), not a
                    # reason to block the deploy.
                    issues.append(Issue('warning', 'sitemap-image-404',
                                        f'image <loc> has no file on disk: {u}', sitemap))

            # No <lastmod> may be in the future.
            for e in root.iter(f'{{{sm_ns}}}lastmod'):
                if not e.text:
                    continue
                try:
                    d = datetime.fromisoformat(e.text.strip().replace('Z', '+00:00')).date()
                except (ValueError, AttributeError):
                    continue
                if d > today:
                    issues.append(Issue('error', 'sitemap-future-lastmod',
                                        f'<lastmod> {e.text.strip()} is in the future', sitemap))

    # ── robots.txt ───────────────────────────────────────────────────────────
    robots = public_dir / 'robots.txt'
    if not robots.exists():
        issues.append(Issue('error', 'robots-missing', 'public/robots.txt not found', robots))
    else:
        txt = robots.read_text(encoding='utf-8', errors='ignore')
        if f'Sitemap: {target}/sitemap.xml' not in txt:
            issues.append(Issue('error', 'robots-sitemap-directive',
                                f'robots.txt lacks "Sitemap: {target}/sitemap.xml"', robots))
        # A bare "Disallow: /" under a global User-agent would deindex the site.
        if re.search(r'(?im)^\s*Disallow:\s*/\s*$', txt):
            issues.append(Issue('error', 'robots-disallow-all',
                                'robots.txt contains a blanket "Disallow: /"', robots))
        if wp_host in txt:
            issues.append(Issue('error', 'robots-wp-host-leak',
                                f'robots.txt references the WordPress host {wp_host}', robots))

    # ── RSS feed ─────────────────────────────────────────────────────────────
    feed = public_dir / 'feed' / 'index.xml'
    if not feed.exists():
        issues.append(Issue('warning', 'feed-missing', 'public/feed/index.xml not found', feed))
    else:
        feed_txt = feed.read_text(encoding='utf-8', errors='ignore')
        try:
            ET.fromstring(feed_txt)
        except ET.ParseError as exc:
            issues.append(Issue('error', 'feed-parse-error',
                                f'feed/index.xml is not valid XML: {exc}', feed))
        if wp_host in feed_txt:
            issues.append(Issue('error', 'feed-wp-host-leak',
                                f'RSS feed references the WordPress host {wp_host}', feed))

    return issues


def main(argv):
    # Usage: validate_seo.py [public_dir] [--baseline-sitemap PATH]
    args = list(argv[1:])
    baseline = None
    if '--baseline-sitemap' in args:
        i = args.index('--baseline-sitemap')
        if i + 1 >= len(args):
            print('❌ --baseline-sitemap needs a path', file=sys.stderr)
            return 2
        baseline = Path(args[i + 1])
        del args[i:i + 2]
    public_dir = Path(args[0] if args else 'public').resolve()
    if not public_dir.is_dir():
        print(f'❌ {public_dir} is not a directory', file=sys.stderr)
        return 2

    html_files = sorted(public_dir.rglob('index.html')) + sorted(public_dir.rglob('*.html'))
    # rglob('index.html') and rglob('*.html') overlap — dedupe.
    html_files = sorted(set(html_files))

    print(f'🔍 Validating SEO on {len(html_files)} HTML files in {public_dir}')
    all_issues: list = []
    for f in html_files:
        all_issues.extend(validate_page(f, public_dir))

    # Site-wide artifacts (sitemap.xml, robots.txt, RSS feed).
    all_issues.extend(validate_site_artifacts(public_dir, baseline))

    errors    = [i for i in all_issues if i.severity == 'error']
    warnings  = [i for i in all_issues if i.severity == 'warning']

    # Group by category so the report stays readable.
    by_cat: dict = defaultdict(list)
    for issue in all_issues:
        by_cat[(issue.severity, issue.category)].append(issue)

    print()
    print('=' * 70)
    print('📊 SEO VALIDATION SUMMARY')
    print('=' * 70)
    print(f'📄 HTML files checked:    {len(html_files)}')
    print(f'❌ Errors:                {len(errors)}')
    print(f'⚠️  Warnings:              {len(warnings)}')
    print()

    if all_issues:
        print('--- by category ---')
        for (sev, cat), items in sorted(by_cat.items()):
            print(f'  {sev:8}  {cat:35}  {len(items)} page(s)')
        print()

    if errors:
        print('🚨 ERRORS — these will fail the build:')
        # Print first N per category so the log doesn't explode on a wide breakage.
        seen_cat: dict = defaultdict(int)
        for issue in errors:
            seen_cat[issue.category] += 1
            if seen_cat[issue.category] <= 5:
                print(f'   • {issue}')
            elif seen_cat[issue.category] == 6:
                # Count the rest silently.
                print(f'   ... (more {issue.category} errors suppressed)')

    if warnings:
        print()
        print('⚠️  WARNINGS — visible, not failing:')
        seen_cat = defaultdict(int)
        for issue in warnings:
            seen_cat[issue.category] += 1
            if seen_cat[issue.category] <= 3:
                print(f'   • {issue}')
            elif seen_cat[issue.category] == 4:
                print(f'   ... (more {issue.category} warnings suppressed)')

    print()
    if errors:
        print(f'❌ SEO validation failed ({len(errors)} error(s))')
        return 1
    print('✅ SEO validation passed')
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv))
