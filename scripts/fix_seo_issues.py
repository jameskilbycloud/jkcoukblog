#!/usr/bin/env python3
"""
SEO Issues Fixer
Fixes common SEO problems in generated HTML files
"""

import os
import sys
import json
from collections import defaultdict
from pathlib import Path
from bs4 import BeautifulSoup
import re

# Import config for target domain
sys.path.insert(0, str(Path(__file__).parent))
def _hostname(url):
    """Strip scheme + trailing slash from a URL → bare hostname string."""
    if not url:
        return None
    return url.replace('https://', '').replace('http://', '').rstrip('/').split('/')[0]


try:
    from config import Config
    TARGET_DOMAIN = Config.TARGET_DOMAIN
    HOMEPAGE_TITLE = getattr(Config, 'HOMEPAGE_TITLE', None)
    TWITTER_HANDLE = getattr(Config, 'TWITTER_HANDLE', None)
    NOINDEX_PATH_PATTERNS = tuple(
        re.compile(p) for p in getattr(Config, 'NOINDEX_PATH_PATTERNS', ())
    )
    PERSON_CANONICAL_NAMES = tuple(getattr(Config, 'PERSON_CANONICAL_NAMES', ()))
    PERSON_SAME_AS = tuple(getattr(Config, 'PERSON_SAME_AS', ()))
    PERSON_JOB_TITLE = getattr(Config, 'PERSON_JOB_TITLE', None)
    PERSON_KNOWS_ABOUT = tuple(getattr(Config, 'PERSON_KNOWS_ABOUT', ()))
    PERSON_AWARDS = tuple(getattr(Config, 'PERSON_AWARDS', ()))
    TOPIC_ENTITIES = dict(getattr(Config, 'TOPIC_ENTITIES', {}))
    WP_HOST = _hostname(getattr(Config, 'WP_URL', None))
    TARGET_HOST = _hostname(TARGET_DOMAIN)
    SEO_TITLE_MAX_CHARS = Config.SEO_TITLE_MAX_CHARS
    SEO_META_DESC_MIN_CHARS = Config.SEO_META_DESC_MIN_CHARS
    SEO_META_DESC_MAX_CHARS = Config.SEO_META_DESC_MAX_CHARS
    NOINDEX_CONTENT_ALLOWLIST = tuple(getattr(Config, 'NOINDEX_CONTENT_ALLOWLIST', ()))
    ABOUT_PAGE_PATH = getattr(Config, 'ABOUT_PAGE_PATH', None)
except (ImportError, AttributeError):
    TARGET_DOMAIN = 'https://jameskilby.co.uk'
    HOMEPAGE_TITLE = None
    TWITTER_HANDLE = None
    NOINDEX_PATH_PATTERNS = ()
    PERSON_CANONICAL_NAMES = ()
    PERSON_SAME_AS = ()
    PERSON_JOB_TITLE = None
    PERSON_KNOWS_ABOUT = ()
    PERSON_AWARDS = ()
    TOPIC_ENTITIES = {}
    WP_HOST = None
    TARGET_HOST = _hostname(TARGET_DOMAIN)
    SEO_TITLE_MAX_CHARS = 60
    SEO_META_DESC_MIN_CHARS = 120
    SEO_META_DESC_MAX_CHARS = 160
    NOINDEX_CONTENT_ALLOWLIST = ()
    ABOUT_PAGE_PATH = None

# A WordPress author-archive URL used as a Person @id by Rank Math. The static
# site never generates /author/ pages, so these ids point at a 404.
_WP_AUTHOR_ID_RE = re.compile(r'/author/[^/]+/?$')

# ISO-8601 datetime with no UTC offset, e.g. Rank Math saved-schema
# "2026-04-10T11:36:03".
_NAIVE_DATETIME_RE = re.compile(r'^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(:\d{2}(\.\d+)?)?$')


class SEOFixer:
    """Fix SEO issues in HTML files"""

    # The order the fixes run in. Single source of truth for both
    # process_file() and html_transformer.HTMLTransformer._apply_seo_fixes
    # (via apply_all), so a new fix only has to be added here. Order matters:
    # e.g. fix_canonical_url before fix_jsonld_absolute_ids (which anchors
    # fragment @ids to the canonical), and fix_og_meta_alignment last so it
    # mirrors the final <title>/description.
    FIX_ORDER = (
        'fix_title_length',
        'fix_homepage_title',
        'lock_homepage_h1_text',
        'fix_title_drop_brand_suffix',
        'fix_thin_archive_noindex',
        'fix_meta_description',
        'fix_multiple_h1',
        'ensure_image_alt_text',
        'fix_og_absolute_urls',
        'fix_canonical_url',
        'fix_jsonld_absolute_ids',
        'fix_blogposting_to_techarticle',
        'fix_breadcrumb_positions',
        'fix_dedupe_breadcrumblist',
        'fix_techarticle_dedupe_and_dates',
        'fix_jsonld_headline_brand_suffix',
        'fix_article_entity_links',
        'fix_person_name',
        'fix_person_enrichment',
        'fix_organization_sameas',
        'fix_about_profilepage',
        'fix_og_site_name',
        'fix_twitter_attribution',
        'fix_wordpress_host_leak',
        'fix_og_meta_alignment',
        'fix_malformed_stylesheet_attr',
    )

    # Cap on per-error lines printed / annotated, so a site-wide breakage
    # doesn't flood the build log.
    _MAX_ERROR_LINES = 20

    def __init__(self, public_dir='public'):
        self.public_dir = Path(public_dir)
        self.files_fixed = 0
        self.issues_fixed = 0
        # (file_path, fix name, exception) for every fix that raised.
        self.errors = []

    def apply_all(self, soup, file_path):
        """Run every fix in FIX_ORDER on an already-parsed soup.

        Each fix is isolated: one that raises is recorded in self.errors and
        the remaining fixes still run (previously a single exception dropped
        every fix for the page, silently). Returns True if anything changed.
        """
        modified = False
        for name in self.FIX_ORDER:
            try:
                if getattr(self, name)(soup, file_path):
                    modified = True
            except Exception as e:
                self.errors.append((file_path, name, e))
                if len(self.errors) <= self._MAX_ERROR_LINES:
                    print(f"⚠️  SEO fix {name} failed on {file_path}: {e!r}")
        return modified

    def report_errors(self):
        """Print a summary of failed fixes (and GitHub annotations in CI).
        Returns the error count."""
        if not self.errors:
            return 0
        print(f"\n❌ {len(self.errors)} SEO fix call(s) raised:")
        in_ci = bool(os.environ.get('GITHUB_ACTIONS'))
        for file_path, name, e in self.errors[:self._MAX_ERROR_LINES]:
            print(f"   • {name}: {file_path}: {e!r}")
            if in_ci:
                print(f"::warning title=SEO fix failed::{name} on {file_path}: {e!r}")
        if len(self.errors) > self._MAX_ERROR_LINES:
            print(f"   … and {len(self.errors) - self._MAX_ERROR_LINES} more")
        out = os.environ.get('GITHUB_OUTPUT')
        if out:
            try:
                with open(out, 'a', encoding='utf-8') as fh:
                    fh.write(f"seo_fix_errors={len(self.errors)}\n")
            except OSError:
                pass
        return len(self.errors)

    def process_all_files(self):
        """Process all HTML files. Returns the number of fix errors."""
        html_files = list(self.public_dir.rglob('*.html'))

        # Exclude feeds and sitemaps
        html_files = [f for f in html_files if not any(
            pattern in str(f) for pattern in ['feed/', 'sitemap']
        )]

        print(f"🔧 Fixing SEO issues in {len(html_files)} HTML files...")

        for html_file in html_files:
            if self.process_file(html_file):
                self.files_fixed += 1

        print(f"\n✅ Fixed {self.files_fixed} files")
        print(f"   Resolved {self.issues_fixed} SEO issues")
        return self.report_errors()

    def process_file(self, file_path):
        """Process a single HTML file"""
        try:
            with open(file_path, 'r', encoding='utf-8') as f:
                html = f.read()
        except (OSError, UnicodeDecodeError) as e:
            self.errors.append((file_path, 'read', e))
            return False

        soup = BeautifulSoup(html, 'html.parser')
        if not self.apply_all(soup, file_path):
            return False
        with open(file_path, 'w', encoding='utf-8') as f:
            f.write(str(soup))
        return True

    # When a previous build truncated the <title>, it ends with this literal
    # ellipsis. We restore the full title from JSON-LD if we can find it.
    _TRUNCATED_TITLE_SUFFIX = '...'

    def fix_title_length(self, soup, file_path):
        """Repair broken <title> tags from previous builds and normalize.

        Older versions of this method brutally truncated any <title> over
        60 chars by chopping it at 57 chars and appending a literal '...'.
        That signalled "broken/auto-generated content" to Google and was
        the dominant cause of "Crawled — currently not indexed" in GSC
        (40 of 72 posts had it). Restore the full title from JSON-LD
        TechArticle.headline / Article.headline / WebPage.name when we
        find a previously-truncated title; otherwise leave the title
        alone so Google handles display truncation itself.
        """
        title_tag = soup.find('title')
        if not title_tag:
            return False

        title_text = title_tag.get_text().strip()
        if not title_text.endswith(self._TRUNCATED_TITLE_SUFFIX):
            return False

        full_title = self._extract_title_from_jsonld(soup)
        if not full_title or full_title == title_text:
            return False

        # HTML-entity-decode (JSON-LD often holds &amp; / &#039; etc.)
        import html as _html
        full_title = _html.unescape(full_title).strip()
        if not full_title or full_title == title_text:
            return False

        title_tag.string = full_title
        self.issues_fixed += 1
        print(f"   📏 Restored truncated title from JSON-LD: {file_path.name}")
        return True

    def fix_homepage_title(self, soup, file_path):
        """Replace the homepage <title>/og:title/twitter:title with the
        canonical short title from Config.HOMEPAGE_TITLE.

        Rank Math emits a 150-char title built by concatenating site
        name + tagline + description. Google rewrites anything beyond
        ~58 chars in SERPs, so the result is unpredictable. Lock it to
        a tested ~60-char string so SERPs and social previews stay
        consistent.
        """
        if not HOMEPAGE_TITLE:
            return False
        try:
            rel = file_path.resolve().relative_to(self.public_dir.resolve())
        except (ValueError, AttributeError):
            return False
        # Homepage is exactly public_dir/index.html
        if str(rel) != 'index.html':
            return False

        modified = False

        title_tag = soup.find('title')
        if title_tag and (title_tag.get_text() or '').strip() != HOMEPAGE_TITLE:
            title_tag.string = HOMEPAGE_TITLE
            modified = True

        og_title = soup.find('meta', attrs={'property': 'og:title'})
        if og_title and og_title.get('content') != HOMEPAGE_TITLE:
            og_title['content'] = HOMEPAGE_TITLE
            modified = True

        tw_title = soup.find('meta', attrs={'name': 'twitter:title'})
        if tw_title and tw_title.get('content') != HOMEPAGE_TITLE:
            tw_title['content'] = HOMEPAGE_TITLE
            modified = True

        if modified:
            self.issues_fixed += 1
            print(f"   🏷️  Locked homepage title to canonical form ({len(HOMEPAGE_TITLE)} chars)")
        return modified

    def lock_homepage_h1_text(self, soup, file_path):
        """Replace the homepage <h1> with Config.HOMEPAGE_TITLE.

        WordPress emits "James Kilby" (the site name) as the homepage h1
        — fine for a personal home page but thin for a content-heavy
        blog where the h1 is one of Google's strongest topic signals.
        Lock it to the same canonical descriptive title we already use
        for <title>/og:title so the heading conveys what the site is
        actually about (VMware, homelab, cloud infrastructure).

        Targets only the first/primary h1 in the document. Runs after
        page_seo_meta.PageSeoMeta.ensure_homepage_h1() (called via
        WordPressStaticGenerator.process_html), which guarantees an h1
        exists structurally but doesn't touch its text — this method
        assumes that stage already ran and requires an h1 to be present
        (returns False otherwise).
        """
        if not HOMEPAGE_TITLE:
            return False
        try:
            rel = file_path.resolve().relative_to(self.public_dir.resolve())
        except (ValueError, AttributeError):
            return False
        if str(rel) != 'index.html':
            return False

        h1 = soup.find('h1')
        if not h1:
            return False
        current = h1.get_text(strip=True)
        if current == HOMEPAGE_TITLE:
            return False

        # Replace inner content with a single text node; preserves any class
        # / id attributes on the h1 element itself so styling doesn't break.
        h1.clear()
        h1.string = HOMEPAGE_TITLE

        self.issues_fixed += 1
        print(f"   🅷  Locked homepage <h1> to canonical form (was {current[:40]!r}, now {len(HOMEPAGE_TITLE)} chars)")
        return True

    # Brand suffixes we strip from social-share titles. The leading separator
    # is intentional — only collapse the suffix when it appears at the END of
    # the title (e.g. "Foo - James Kilby" → "Foo"), never mid-string.
    _BRAND_SUFFIX_RE = re.compile(
        r"\s+[-–—|]\s+James\s+Kilby\s*$",
        re.IGNORECASE,
    )

    # Google truncates titles past roughly this width in the SERP. Keep the
    # brand suffix only when the WHOLE title (body + suffix) still fits; once
    # keeping it would push the title over this target, shed it so the body
    # gets the full width and doesn't render with a clipped "… - James Kilby".
    _TITLE_SERP_MAX_CHARS = SEO_TITLE_MAX_CHARS

    def fix_title_drop_brand_suffix(self, soup, file_path):
        """Drop the " - James Kilby" suffix from <title> when keeping it would
        push the title past the SERP length target.

        Rank Math appends a site-name suffix to every post title. When the full
        title (body + " - James Kilby") exceeds ~60 chars, the suffix gets
        clipped by Google anyway — so we shed it pre-emptively to give the body
        the full width and remove the "…" tail. Short titles whose full length
        still fits keep the suffix for brand recall.

        Skipped for:
          - The homepage (fix_homepage_title locks its own title)
          - Pages where <title> has no recognisable brand suffix
          - Pages where the full title still fits within the SERP target
          - Pages where stripping the suffix would not actually shorten
            the title (defensive — should never happen given the regex)
        """
        # Homepage uses fix_homepage_title — leave it alone.
        try:
            rel = file_path.resolve().relative_to(self.public_dir.resolve())
            if str(rel) == 'index.html':
                return False
        except (ValueError, AttributeError):
            pass

        title_tag = soup.find('title')
        if not title_tag:
            return False
        title_text = (title_tag.get_text() or '').strip()
        if not title_text:
            return False

        body = self._BRAND_SUFFIX_RE.sub('', title_text).strip()
        if body == title_text:
            return False  # no recognisable brand suffix
        if len(title_text) <= self._TITLE_SERP_MAX_CHARS:
            return False  # full title still fits — keep the suffix

        title_tag.string = body
        self.issues_fixed += 1
        print(
            f"   ✂️  Dropped brand suffix from long <title> "
            f"(full {len(title_text)}c > {self._TITLE_SERP_MAX_CHARS}c, "
            f"body now {len(body)}c): {file_path.name}"
        )
        return True

    def fix_og_meta_alignment(self, soup, file_path):
        """Force og:/twitter: title+description to mirror the canonical
        <title> and meta description.

        Rank Math (and similar plugins) sometimes emit LLM-generated
        marketing copy in og:title/og:description that has no relationship
        to the SEO-tuned <title>/meta description. Social previews then
        carry clickbait the article never delivers — a brand-consistency
        problem and a CTR drag.

        Rule:
          - og:title / twitter:title  ← <title> minus brand suffix
          - og:description / twitter:description  ← meta[name=description]

        Skipped for:
          - The homepage (fix_homepage_title locks its own canonical title)
          - Pages where the canonical source field is empty
        """
        # Homepage uses fix_homepage_title — leave it alone.
        try:
            rel = file_path.resolve().relative_to(self.public_dir.resolve())
            if str(rel) == 'index.html':
                return False
        except (ValueError, AttributeError):
            pass

        modified = False

        title_tag = soup.find('title')
        title_text = (title_tag.get_text() or '').strip() if title_tag else ''
        if title_text:
            social_title = self._BRAND_SUFFIX_RE.sub('', title_text).strip()
            for spec in (
                {'property': 'og:title'},
                {'name': 'twitter:title'},
            ):
                tag = soup.find('meta', attrs=spec)
                if tag and (tag.get('content') or '') != social_title:
                    tag['content'] = social_title
                    modified = True

        desc_tag = soup.find('meta', attrs={'name': 'description'})
        desc_text = (desc_tag.get('content') or '').strip() if desc_tag else ''
        if desc_text:
            for spec in (
                {'property': 'og:description'},
                {'name': 'twitter:description'},
            ):
                tag = soup.find('meta', attrs=spec)
                if tag and (tag.get('content') or '') != desc_text:
                    tag['content'] = desc_text
                    modified = True

        # Mirror og:image:alt → twitter:image:alt. Rank Math sets the former
        # but not the latter, so X/Twitter cards ship without image alt text.
        # Only when a twitter:image is actually present (no orphan alt tags).
        og_img_alt = soup.find('meta', attrs={'property': 'og:image:alt'})
        alt_text = (og_img_alt.get('content') or '').strip() if og_img_alt else ''
        twitter_image = soup.find('meta', attrs={'name': 'twitter:image'})
        if alt_text and twitter_image:
            tw_alt = soup.find('meta', attrs={'name': 'twitter:image:alt'})
            if tw_alt:
                if (tw_alt.get('content') or '') != alt_text:
                    tw_alt['content'] = alt_text
                    modified = True
            else:
                twitter_image.insert_after(
                    soup.new_tag('meta', attrs={'name': 'twitter:image:alt', 'content': alt_text})
                )
                modified = True

        if modified:
            self.issues_fixed += 1
            print(f"   🔗 Aligned og:/twitter: social tags with canonical: {file_path.name}")
        return modified

    def fix_jsonld_headline_brand_suffix(self, soup, file_path):
        """Strip the " - James Kilby" site-name suffix from JSON-LD Article
        headline / name.

        Rank Math sets the structured-data headline to the full browser
        <title>, including the site-name suffix. Google's Article guidance is
        that `headline` should be the article headline as users see it, without
        the publisher name (the publisher is already expressed by the
        publisher/isPartOf nodes). Keeping the suffix pollutes the headline
        entity and can read oddly in rich results.

        Note this only cleans the machine-readable headline; the visible
        <title> deliberately keeps the suffix on short titles for brand recall
        (see fix_title_drop_brand_suffix).

        Idempotent.
        """
        ARTICLE_TYPES = {'Article', 'BlogPosting', 'TechArticle', 'NewsArticle'}
        any_modified = False

        for script in soup.find_all('script', type='application/ld+json'):
            try:
                data = json.loads(script.string or '')
            except (json.JSONDecodeError, TypeError):
                continue

            script_changed = False
            stack = [data]
            while stack:
                obj = stack.pop()
                if isinstance(obj, dict):
                    t = obj.get('@type', '')
                    types = {t} if isinstance(t, str) else set(t) if isinstance(t, (list, tuple)) else set()
                    if types & ARTICLE_TYPES:
                        for field in ('headline', 'name'):
                            val = obj.get(field)
                            if isinstance(val, str):
                                cleaned = self._BRAND_SUFFIX_RE.sub('', val).strip()
                                if cleaned and cleaned != val:
                                    obj[field] = cleaned
                                    script_changed = True
                    stack.extend(v for v in obj.values() if isinstance(v, (dict, list)))
                elif isinstance(obj, list):
                    stack.extend(obj)

            if script_changed:
                script.string = json.dumps(data, ensure_ascii=False, separators=(',', ':'))
                any_modified = True

        if any_modified:
            self.issues_fixed += 1
            print(f"   🏷️  Stripped brand suffix from JSON-LD headline: {file_path.name}")
        return any_modified

    def fix_dedupe_breadcrumblist(self, soup, file_path):
        """Drop standalone BreadcrumbList JSON-LD blocks when an @graph
        block on the same page already contains a BreadcrumbList.

        Background: breadcrumb_navigation.BreadcrumbNavigation.add_breadcrumb_navigation()
        emits a standalone BreadcrumbList JSON-LD block as a safety net
        for pages where Rank Math doesn't. On pages where Rank Math
        DOES emit one inside the main @graph, we end up with two —
        which Search Console flags as "Breadcrumbs item not specified"
        and which dilutes the rich-result signal.

        Strategy: if the page has at least one @graph-embedded
        BreadcrumbList, drop every standalone (non-@graph) BreadcrumbList
        block. The @graph entry is preferred because it is co-located
        with the rest of the page's structured data and references the
        same @id namespace.
        """
        import json as _json

        graph_breadcrumbs = 0
        standalone_scripts = []

        for script in soup.find_all('script', type='application/ld+json'):
            raw = script.string or ''
            if not raw.strip():
                continue
            try:
                data = _json.loads(raw)
            except _json.JSONDecodeError:
                continue
            if isinstance(data, dict) and isinstance(data.get('@graph'), list):
                if any(
                    isinstance(n, dict) and n.get('@type') == 'BreadcrumbList'
                    for n in data['@graph']
                ):
                    graph_breadcrumbs += 1
            elif isinstance(data, dict) and data.get('@type') == 'BreadcrumbList':
                standalone_scripts.append(script)

        if graph_breadcrumbs == 0 or not standalone_scripts:
            return False

        for s in standalone_scripts:
            s.decompose()

        self.issues_fixed += 1
        print(
            f"   🍞 Removed {len(standalone_scripts)} duplicate standalone "
            f"BreadcrumbList JSON-LD: {file_path.name}"
        )
        return True

    # Rank Math's robots value for an indexable page; restored when a path
    # leaves NOINDEX_PATH_PATTERNS (see fix_thin_archive_noindex).
    _DEFAULT_ROBOTS = 'index, follow, max-snippet:-1, max-video-preview:-1, max-image-preview:large'

    def _has_article_jsonld(self, soup):
        """True if any JSON-LD block on the page holds an Article-family node."""
        for script in soup.find_all('script', type='application/ld+json'):
            try:
                data = json.loads(script.string or '')
            except json.JSONDecodeError:
                continue
            nodes = data.get('@graph', [data]) if isinstance(data, dict) else data
            if isinstance(nodes, list) and any(self._is_article_node(n) for n in nodes):
                return True
        return False

    def fix_thin_archive_noindex(self, soup, file_path):
        """Inject <meta name="robots" content="noindex,follow"> on thin
        archive pages (categories, tags, pagination, auto-generated meta
        pages) as defined by Config.NOINDEX_PATH_PATTERNS.

        Why:
          - /category/aws/ is 63 words of unique text → Google's "thin
            content" zone. Categories add crawl cost without ranking value.
          - /page/2/ etc. duplicate the homepage's post snippets.
          - /changelog/, /stats/, /privacy-policy-2/ are utility pages.

        We keep `follow` so Google still discovers post links from these
        pages, and we don't Disallow them in robots.txt (per the comment
        there — Google has to crawl to see the noindex directive).

        Pairs with site_artifacts_builder.SiteArtifactsBuilder._matches_noindex_pattern
        which drops these from sitemap.xml using the same Config list.
        """
        if not NOINDEX_PATH_PATTERNS:
            return False
        try:
            rel = '/' + str(
                file_path.resolve().relative_to(self.public_dir.resolve())
            ).replace('\\', '/')
        except (ValueError, AttributeError):
            return False
        # Convert /foo/bar/index.html → /foo/bar/ for matching
        url_path = re.sub(r'/index\.html$', '/', rel)

        existing = soup.find('meta', attrs={'name': 'robots'})
        existing_content = (existing.get('content') if existing else '') or ''

        if not any(p.match(url_path) for p in NOINDEX_PATH_PATTERNS):
            # A path removed from NOINDEX_PATH_PATTERNS keeps the tag this
            # method injected on an incrementally-seeded page (that is how
            # /evs/ stayed noindexed). Undo it only on content pages (Article
            # JSON-LD, the same test validate_seo uses) and only for our exact
            # injected value: Rank Math writes "noindex, follow" for a
            # deliberate per-page choice, and non-content pages such as
            # 404.html carry the same "noindex,follow" from WordPress.
            if (existing is not None and existing_content == 'noindex,follow'
                    and url_path not in NOINDEX_CONTENT_ALLOWLIST
                    and self._has_article_jsonld(soup)):
                existing['content'] = self._DEFAULT_ROBOTS
                self.issues_fixed += 1
                print(f"   ✅ Removed stale noindex (no longer in config): {url_path}")
                return True
            return False

        if 'noindex' in existing_content.lower():
            return False  # already noindexed — nothing to do

        if existing:
            existing['content'] = 'noindex,follow'
        else:
            head = soup.find('head')
            if not head:
                return False
            new_tag = soup.new_tag(
                'meta',
                attrs={'name': 'robots', 'content': 'noindex,follow'},
            )
            head.append(new_tag)

        self.issues_fixed += 1
        print(f"   🚫 Added noindex,follow to thin archive: {url_path}")
        return True

    @staticmethod
    def _extract_title_from_jsonld(soup):
        """Pull the first plausible full-length title out of any JSON-LD
        block in the page. Order of preference: TechArticle.headline,
        Article.headline, BlogPosting.headline, WebPage.name.
        """
        import json as _json

        preferred = (
            ('TechArticle', 'headline'),
            ('Article', 'headline'),
            ('BlogPosting', 'headline'),
            ('WebPage', 'name'),
            ('CollectionPage', 'name'),
        )

        candidates = {}
        for script in soup.find_all('script', type='application/ld+json'):
            try:
                data = _json.loads(script.string or '')
            except Exception:
                continue
            graph = data.get('@graph', [data]) if isinstance(data, dict) else [data]
            for item in graph:
                if not isinstance(item, dict):
                    continue
                t = item.get('@type')
                types = t if isinstance(t, list) else [t]
                for tt in types:
                    for needle_type, needle_field in preferred:
                        if tt == needle_type and item.get(needle_field):
                            candidates.setdefault(needle_type, item[needle_field])

        for needle_type, _field in preferred:
            if needle_type in candidates:
                return candidates[needle_type]
        return None

    _ARCHIVE_PATH_RE = re.compile(r'^/(category|tag)/|/page/\d+/(index\.html)?$')

    def fix_meta_description(self, soup, file_path):
        """Fix meta description length"""
        meta_desc = soup.find('meta', attrs={'name': 'description'})
        if not meta_desc:
            return False

        # Archive pages (category/tag/pagination): their first <article> is
        # another post's card, so "expanding" from it would give the archive
        # that post's excerpt. page_seo_meta templates their descriptions.
        try:
            rel = '/' + file_path.resolve().relative_to(self.public_dir.resolve()).as_posix()
        except (ValueError, AttributeError):
            rel = ''
        if self._ARCHIVE_PATH_RE.search(rel):
            return False

        desc = meta_desc.get('content', '')
        modified = False

        # Long meta descriptions are not truncated here (Google rewrites
        # snippets and a literal '...' suffix signals broken content).
        # Two repair paths follow:
        #   - desc ends in '...' from a previous build: regenerate cleanly
        #     from the first article paragraph (truncated to a word/sentence
        #     boundary, NOT with another ellipsis)
        #   - desc is too short (<SEO_META_DESC_MIN_CHARS): expand from article content
        #     using the same clean truncation
        too_long = len(desc) > SEO_META_DESC_MAX_CHARS
        broken = desc.endswith('...')
        too_short = len(desc) < SEO_META_DESC_MIN_CHARS

        if too_long and not broken:
            return modified

        if not (broken or too_short):
            return modified

        content_area = (
            soup.find('article') or
            soup.find('main') or
            soup.find(class_=re.compile(
                r'entry.?content|post.?content|article.?body', re.I
            )) or
            soup
        )
        first_p = content_area.find('p')
        if not first_p:
            return modified

        p_text = first_p.get_text().strip()
        if not p_text:
            return modified

        if broken:
            new_desc = self._clean_truncate(p_text, 155)
            label = 'Restored truncated description'
        elif len(p_text) >= SEO_META_DESC_MIN_CHARS:
            new_desc = self._clean_truncate(p_text, 155)
            label = 'Expanded short description'
        elif len(desc + ' ' + p_text) <= SEO_META_DESC_MAX_CHARS:
            new_desc = f"{desc} {p_text}"
            label = 'Expanded short description (concat)'
        else:
            return modified

        if not new_desc or new_desc == desc:
            return modified

        meta_desc['content'] = new_desc
        self.issues_fixed += 1
        print(f"   📝 {label}: {file_path.name}")
        return True

    @staticmethod
    def _clean_truncate(text: str, max_len: int) -> str:
        """Trim text to <=max_len chars at a sentence-end or word boundary.

        Avoids two anti-patterns Google's quality signal picks up on:
        breaking mid-word, and tacking a literal '...' onto the end.
        """
        if len(text) <= max_len:
            return text.strip()
        window = text[:max_len]
        # Prefer cutting at the last sentence terminator.
        for term in ('. ', '! ', '? '):
            idx = window.rfind(term)
            if idx >= max_len // 2:
                return window[: idx + 1].strip()
        # Otherwise fall back to the last word boundary.
        idx = window.rfind(' ')
        if idx > 0:
            return window[:idx].rstrip(',;:—–-').strip()
        return window.strip()

    def fix_multiple_h1(self, soup, file_path):
        """Ensure only one H1 tag per page"""
        h1_tags = soup.find_all('h1')

        if len(h1_tags) <= 1:
            return False

        # Keep the first H1, convert others to H2
        for h1 in h1_tags[1:]:
            h1.name = 'h2'
            self.issues_fixed += 1

        print(f"   🏷️  Fixed multiple H1 tags: {file_path.name} ({len(h1_tags)} → 1)")
        return True

    @staticmethod
    def _filename_alt(src):
        """The alt text older builds invented from an image URL: the file stem,
        with dashes/underscores as spaces, title-cased ('IMG_8711.jpg' →
        'Img 8711'). None for data: URIs and empty sources."""
        if not src or src.startswith('data:'):
            return None
        stem = Path(src.split('?')[0].split('#')[0]).stem
        return stem.replace('-', ' ').replace('_', ' ').title() or None

    def ensure_image_alt_text(self, soup, file_path):
        """Give every <img> an alt attribute without inventing its text.

        - No alt attribute → add alt="" (valid HTML; screen readers skip the
          image). A filename is not a description, so we no longer make one up.
        - alt="" already present → left alone (a deliberate decorative image).
        - alt equal to the title-cased filename that older builds invented
          (e.g. 'Img 8711', 'Screenshot 2022 10 05 At 12.56.21') → reset to "".
          Incrementally seeded pages still carry those.

        Images that end up with alt="" are listed by validate_seo
        (img-alt-missing) so real alt text can be written in WordPress.
        """
        modified = False

        for img in soup.find_all('img'):
            alt = img.get('alt')
            if alt is None:
                img['alt'] = ''
                modified = True
                continue
            if not alt.strip():
                continue
            invented = {
                self._filename_alt(img.get(attr, ''))
                for attr in ('src', 'data-src')
            } - {None}
            if alt.strip() in invented:
                img['alt'] = ''
                modified = True

        if modified:
            self.issues_fixed += 1
            print(f"   🖼️  Normalised missing/filename alt text to alt=\"\": {file_path.name}")

        return modified

    # JSON-LD keys whose string values are URLs/IRIs. Only these are made
    # absolute — text fields (articleBody, FAQ answers, description) can
    # legitimately start with "/" (e.g. "/etc/hosts …").
    JSONLD_URL_KEYS = frozenset({
        '@id', 'url', 'logo', 'image', 'thumbnailUrl', 'contentUrl',
        'embedUrl', 'sameAs', 'item', 'mainEntityOfPage', 'target',
        'urlTemplate', 'discussionUrl', 'license',
    })

    @staticmethod
    def _absolutify_url(value):
        """Root-relative path → absolute on TARGET_DOMAIN; protocol-relative
        "//host/…" → "https://host/…"; anything else unchanged."""
        if not isinstance(value, str):
            return value
        if value.startswith('//'):
            return 'https:' + value
        if value.startswith('/'):
            return f"{TARGET_DOMAIN}{value}"
        return value

    def fix_jsonld_absolute_ids(self, soup, file_path):
        """Ensure JSON-LD @id and URL values are absolute IRIs.

        convert_to_staging.py strips all domain prefixes including those inside
        <script type="application/ld+json"> blocks, turning @id and url values
        like 'https://jameskilby.co.uk/about/' into '/about/'.  Search engines
        and validators require fully-qualified IRIs for @id.

        Also handles fragment-only @ids ("#rank-math-toc"): they are anchored
        to the page's canonical URL, and when several nodes share one (Rank
        Math gives every table-of-contents entry the same id, which JSON-LD
        processors merge into a single node) each gets a numbered suffix.
        """
        modified = False
        URL_KEYS = self.JSONLD_URL_KEYS

        canon = soup.find('link', rel='canonical')
        page_url = (canon.get('href') or '').strip() if canon else ''
        if not page_url.startswith('http'):
            page_url = self._derive_canonical_url(soup, file_path) or ''
        page_url = page_url.split('#')[0]

        scripts = []
        for script in soup.find_all('script', type='application/ld+json'):
            try:
                scripts.append((script, json.loads(script.string or '')))
            except (json.JSONDecodeError, TypeError):
                continue  # malformed JSON-LD – skip silently

        # Count fragment-only @ids across the whole page so duplicates
        # can be told apart.
        frag_counts = defaultdict(int)

        def count_frags(obj):
            if isinstance(obj, dict):
                v = obj.get('@id')
                if isinstance(v, str) and v.startswith('#') and len(obj) > 1:
                    frag_counts[v] += 1
                for val in obj.values():
                    count_frags(val)
            elif isinstance(obj, list):
                for item in obj:
                    count_frags(item)

        for _, data in scripts:
            count_frags(data)
        frag_seen = defaultdict(int)

        def fix_frag_id(obj):
            """Anchor a node's fragment @id to the page URL. A bare
            {"@id": "#x"} reference is anchored but never numbered."""
            v = obj['@id']
            if not page_url:
                return v
            if len(obj) > 1 and frag_counts[v] > 1:
                frag_seen[v] += 1
                return f"{page_url}{v}-{frag_seen[v]}"
            return f"{page_url}{v}"

        def fix_node(obj):
            """Recursively walk a JSON-LD node and absolutify URL fields."""
            nonlocal modified
            if isinstance(obj, dict):
                for key, val in obj.items():
                    if key == '@id' and isinstance(val, str) and val.startswith('#'):
                        new_val = fix_frag_id(obj)
                    elif key in URL_KEYS and isinstance(val, str):
                        new_val = self._absolutify_url(val)
                    elif key in URL_KEYS and isinstance(val, list):
                        new_val = [self._absolutify_url(v) for v in val]
                    else:
                        new_val = val
                    if new_val != val:
                        obj[key] = new_val
                        modified = True
                    # Always recurse into nested dicts/lists so that e.g.
                    # "image": {"@id": "/#logo", "url": "/..."} gets fixed too.
                    if isinstance(obj[key], (dict, list)):
                        fix_node(obj[key])
            elif isinstance(obj, list):
                for item in obj:
                    fix_node(item)

        for script, data in scripts:
            before = modified
            modified = False
            fix_node(data)
            if modified:
                script.string = json.dumps(data, ensure_ascii=False,
                                           separators=(',', ':'))
            modified = modified or before

        if modified:
            self.issues_fixed += 1
            print(f"   🔗 Fixed relative JSON-LD @id/url values: {file_path.name}")

        return modified

    def fix_canonical_url(self, soup, file_path):
        """Ensure every page has an absolute canonical <link> in <head>.

        Two failure modes are handled:
        1. Canonical tag present but relative (href starts with "/") — fix it.
        2. Canonical tag absent entirely — inject one.  This happens when
           WordPress/Rank Math fails to emit a canonical tag, which causes
           the static build to inherit that omission.  Without a canonical,
           Google may treat jameskilby.co.uk and jkcoukblog.pages.dev as
           separate duplicate sites and split index credit between them.

        URL derivation priority (most→least reliable):
          a) og:url meta tag — already fixed to absolute by fix_og_absolute_urls
          b) File path relative to public_dir — always available as fallback
        """
        head = soup.find('head')
        if not head:
            return False

        canon = soup.find('link', rel='canonical')

        # ── Case 1: tag exists but href is relative ──────────────────────────
        if canon:
            href = canon.get('href', '')
            if href.startswith('/'):
                canon['href'] = f"{TARGET_DOMAIN}{href}"
                self.issues_fixed += 1
                print(f"   🔗 Fixed relative canonical URL: {file_path.name}")
                return True
            return False  # already absolute — nothing to do

        # ── Case 2: tag is missing entirely — derive and inject ──────────────
        canonical_url = self._derive_canonical_url(soup, file_path)
        if not canonical_url:
            return False

        new_tag = soup.new_tag('link', rel='canonical', href=canonical_url)
        head.append(new_tag)
        self.issues_fixed += 1
        print(f"   🔗 Injected missing canonical URL ({canonical_url}): {file_path.name}")
        return True

    def _derive_canonical_url(self, soup, file_path):
        """Return the absolute canonical URL for this page.

        Tries og:url first (most accurate), falls back to file-path derivation.
        """
        # Prefer og:url — it's set by WordPress/Rank Math and already
        # absolutified by fix_og_absolute_urls earlier in the pipeline.
        og_url = soup.find('meta', property='og:url')
        if og_url:
            content = og_url.get('content', '').strip()
            if content.startswith('https://') or content.startswith('http://'):
                return content

        # Fallback: derive from file path relative to the public dir.
        # e.g. .../public/2022/11/some-post/index.html → /2022/11/some-post/
        try:
            rel = file_path.relative_to(self.public_dir)
            parts = rel.parts
            # Strip trailing index.html
            if parts and parts[-1] == 'index.html':
                parts = parts[:-1]
            url_path = '/' + '/'.join(parts)
            if url_path != '/' and not url_path.endswith('/'):
                url_path += '/'
            return f"{TARGET_DOMAIN}{url_path}"
        except ValueError:
            return None

    def fix_blogposting_to_techarticle(self, soup, file_path):
        """Upgrade BlogPosting @type to TechArticle for technical posts.

        TechArticle is a schema.org subtype of Article targeted at technical
        documentation.  Upgrading from BlogPosting signals to Google that the
        content is expert-level technical writing, which improves eligibility
        for rich results in technical search queries.
        """
        import json as _json

        modified = False

        for script in soup.find_all('script', type='application/ld+json'):
            try:
                data = _json.loads(script.string or '')
                script_modified = False

                # Walk both flat docs and @graph arrays
                nodes = (
                    data.get('@graph', [data])
                    if isinstance(data, dict) and '@graph' in data
                    else ([data] if isinstance(data, dict) else data)
                )

                for node in nodes:
                    if not isinstance(node, dict):
                        continue
                    schema_type = node.get('@type', '')
                    is_blogpost = (
                        schema_type == 'BlogPosting'
                        or (isinstance(schema_type, list) and 'BlogPosting' in schema_type)
                    )
                    if is_blogpost:
                        node['@type'] = 'TechArticle'
                        script_modified = True
                    # Older builds stamped proficiencyLevel "Expert" on every
                    # post, diary posts included. It isn't a claim we can
                    # make per post, so drop the blanket value.
                    is_tech = (schema_type == 'TechArticle'
                               or (isinstance(schema_type, list) and 'TechArticle' in schema_type))
                    if (is_blogpost or is_tech) and node.get('proficiencyLevel') == 'Expert':
                        del node['proficiencyLevel']
                        script_modified = True

                if script_modified:
                    modified = True
                    script.string = _json.dumps(
                        data, ensure_ascii=False, separators=(',', ':')
                    )

            except (_json.JSONDecodeError, TypeError):
                continue

        if modified:
            self.issues_fixed += 1
            print(f"   📄 Upgraded BlogPosting → TechArticle: {file_path.name}")

        return modified

    def fix_breadcrumb_positions(self, soup, file_path):
        """Coerce BreadcrumbList position values from strings to integers.

        The schema.org spec defines position as an Integer.  Rank Math sometimes
        outputs it as a JSON string ("1") which causes warnings in Google's Rich
        Results Test.
        """
        import json as _json

        modified = False

        def _coerce(obj):
            nonlocal modified
            if isinstance(obj, dict):
                if obj.get('@type') == 'ListItem' and 'position' in obj:
                    pos = obj['position']
                    if isinstance(pos, str):
                        try:
                            obj['position'] = int(pos)
                            modified = True
                        except ValueError:
                            pass
                for val in obj.values():
                    if isinstance(val, (dict, list)):
                        _coerce(val)
            elif isinstance(obj, list):
                for item in obj:
                    _coerce(item)

        for script in soup.find_all('script', type='application/ld+json'):
            try:
                data = _json.loads(script.string or '')
                before = modified
                _coerce(data)
                if modified != before:
                    script.string = _json.dumps(
                        data, ensure_ascii=False, separators=(',', ':')
                    )
            except (_json.JSONDecodeError, TypeError):
                continue

        if modified:
            self.issues_fixed += 1
            print(f"   🍞 Fixed BreadcrumbList position types: {file_path.name}")

        return modified

    # Article-family types we consider for dedupe + date injection. Order
    # matters when collapsing duplicates — earlier types are "more specific"
    # and preferred over later ones in a tie.
    _ARTICLE_TYPES = (
        'TechArticle', 'NewsArticle', 'ScholarlyArticle', 'BlogPosting', 'Article',
    )

    def fix_techarticle_dedupe_and_dates(self, soup, file_path):
        """Clean up duplicate Article-family entries in JSON-LD @graph and
        inject missing datePublished + dateModified.

        Rank Math sometimes emits two Article-family entries in the same
        @graph with the same headline/articleBody but different @ids — one
        complete (with dates), one a strict subset (no dates). The dateless
        one fails Google's required-field validation for the Article rich
        result.

        Strategy:
          1. Within each <script type="application/ld+json"> block:
             a. Group Article-family entries by (@type, headline, articleBody).
             b. For each group of duplicates, keep the most "complete" entry
                (most populated key fields) and drop the rest.
          2. For each surviving Article-family entry that's still missing
             datePublished / dateModified, inject from <meta property=
             "article:published_time" / "article:modified_time">.
          3. Overwrite Article dates with the same graph's WebPage dates
             (offset-aware, real WordPress values) or add +00:00 to naive
             ones, then copy them to article:published_time/modified_time.

        Idempotent — re-running on a cleaned file is a no-op.
        """
        # Pull fallback dates from the article meta tags (always emitted by
        # Rank Math for Article-type WordPress posts).
        pub_meta = soup.find('meta', attrs={'property': 'article:published_time'})
        mod_meta = soup.find('meta', attrs={'property': 'article:modified_time'})
        fallback_published = (pub_meta.get('content') if pub_meta else None) or None
        fallback_modified = (
            (mod_meta.get('content') if mod_meta else None) or fallback_published
        )

        def is_article(item):
            if not isinstance(item, dict):
                return False
            t = item.get('@type')
            types = t if isinstance(t, list) else [t]
            return any(tt in self._ARTICLE_TYPES for tt in types if isinstance(tt, str))

        def completeness(item):
            """Score by which key Article fields are populated."""
            return sum(1 for f in (
                'datePublished', 'dateModified', 'url', 'author',
                'description', 'image', 'publisher', 'mainEntityOfPage',
                'articleBody', 'articleSection',
            ) if item.get(f))

        blocks_modified = 0
        article_dates = None  # (published, modified) of the first Article node
        for script in soup.find_all('script', type='application/ld+json'):
            raw = script.string or ''
            if not raw.strip():
                continue
            try:
                data = json.loads(raw)
            except json.JSONDecodeError:
                continue
            if not isinstance(data, dict) or not isinstance(data.get('@graph'), list):
                continue

            graph = data['@graph']
            block_changed = False

            # ── Step 1: dedupe Article-family entries within @graph ────────
            groups = defaultdict(list)
            for idx, item in enumerate(graph):
                if not is_article(item):
                    continue
                t = item.get('@type')
                sig = (
                    str(t),
                    str(item.get('headline', ''))[:120],
                    str(item.get('articleBody', ''))[:200],
                )
                groups[sig].append(idx)

            to_drop = set()
            for indices in groups.values():
                if len(indices) <= 1:
                    continue
                best = max(indices, key=lambda i: completeness(graph[i]))
                to_drop.update(i for i in indices if i != best)

            if to_drop:
                graph = [item for i, item in enumerate(graph) if i not in to_drop]
                data['@graph'] = graph
                block_changed = True

            # ── Step 2: inject missing dates into surviving entries ────────
            if fallback_published:
                for item in graph:
                    if not is_article(item):
                        continue
                    if not item.get('datePublished'):
                        item['datePublished'] = fallback_published
                        block_changed = True
                    if not item.get('dateModified'):
                        item['dateModified'] = fallback_modified
                        block_changed = True

            # ── Step 3: reconcile dates with the WebPage node ──────────────
            # Rank Math *saved* schemas (@id …#schema-NNNNN) freeze the dates
            # at the moment the schema was saved, with no UTC offset. The
            # WebPage node in the same @graph carries WordPress's real
            # post_date/post_modified with an offset, so it wins. Without a
            # WebPage node, naive values get +00:00 (WP REST date_gmt is UTC).
            webpage = next(
                (n for n in graph if isinstance(n, dict)
                 and 'WebPage' in (n.get('@type') if isinstance(n.get('@type'), list) else [n.get('@type')])),
                None,
            )
            for item in graph:
                if not is_article(item):
                    continue
                for field in ('datePublished', 'dateModified'):
                    value = item.get(field)
                    source = webpage.get(field) if webpage else None
                    if source and not _NAIVE_DATETIME_RE.match(str(source)):
                        new = source
                    elif isinstance(value, str) and _NAIVE_DATETIME_RE.match(value):
                        new = value + '+00:00'
                    else:
                        continue
                    if new != value:
                        item[field] = new
                        block_changed = True
                if article_dates is None:
                    article_dates = (item.get('datePublished'), item.get('dateModified'))

            if block_changed:
                # Compact serialization — matches how Rank Math emits it,
                # so the diff stays minimal on pages already clean.
                script.string = json.dumps(
                    data, separators=(',', ':'), ensure_ascii=False
                )
                blocks_modified += 1

        # Keep article:*_time in step with the Article node: the sitemap's
        # <lastmod> and social crawlers read these meta tags, not JSON-LD.
        meta_changed = False
        if article_dates:
            for tag, value in ((pub_meta, article_dates[0]), (mod_meta, article_dates[1])):
                if tag is not None and value and tag.get('content') != value:
                    tag['content'] = value
                    meta_changed = True

        if blocks_modified or meta_changed:
            self.issues_fixed += 1
            print(f"   🧬 Cleaned JSON-LD Article duplicates/dates: {file_path.name}")
        return blocks_modified > 0 or meta_changed

    # Cap on `mentions` entities per article — past a handful it stops helping
    # entity reconciliation and just bloats the @graph.
    _MAX_MENTIONS = 8

    def _is_article_node(self, item):
        """True if item is an Article-family JSON-LD node (see _ARTICLE_TYPES)."""
        if not isinstance(item, dict):
            return False
        t = item.get('@type')
        types = t if isinstance(t, list) else [t]
        return any(tt in self._ARTICLE_TYPES for tt in types if isinstance(tt, str))

    @staticmethod
    def _match_topic_entities(*texts):
        """Match Config.TOPIC_ENTITIES keys (whole-word, case-insensitive)
        against the given text fragments.

        Returns an ordered, name-deduplicated list of ``(match_term, entity)``
        tuples in TOPIC_ENTITIES declaration order.
        """
        if not TOPIC_ENTITIES:
            return []
        haystacks = [t for t in texts if t]
        if not haystacks:
            return []
        matched = []
        seen = set()
        for term, entity in TOPIC_ENTITIES.items():
            pattern = re.compile(r'\b' + re.escape(term) + r'\b', re.IGNORECASE)
            if any(pattern.search(h) for h in haystacks):
                key = entity['name'].lower()
                if key not in seen:
                    seen.add(key)
                    matched.append((term, entity))
        return matched

    @staticmethod
    def _entity_node(entity):
        """Build a schema.org Thing node from a TOPIC_ENTITIES entry.

        `@id` points at the most authoritative identifier (Wikidata URI when
        present — it makes the most stable IRI); `sameAs` carries the full list.
        """
        same_as = list(entity.get('sameAs', ()))
        node = {'@type': 'Thing', 'name': entity['name']}
        if same_as:
            wikidata = next((u for u in same_as if 'wikidata.org' in u), None)
            node['@id'] = wikidata or same_as[0]
            node['sameAs'] = same_as if len(same_as) > 1 else same_as[0]
        return node

    @staticmethod
    def _link_author_to_person(item, person_id):
        """Point item['author'](s) at the canonical Person ``@id``.

        Adds ``@id`` to any author object that lacks one, or — when the article
        has no author at all — sets a reference to the known Person (safe only
        because the caller has confirmed that Person node exists in the graph;
        single-author blog). An author pointing at a WordPress ``/author/<slug>/``
        archive (Rank Math's ``{"@id": ".../author/admin/", "name": "James"}``)
        is replaced by a bare reference: that URL is a 404 on the static site
        and splits the author into a second entity. Idempotent. Returns True if
        anything changed.
        """
        author = item.get('author')
        if author is None:
            item['author'] = {'@id': person_id}
            return True
        authors = author if isinstance(author, list) else [author]
        changed = False
        for i, a in enumerate(authors):
            if not isinstance(a, dict):
                continue
            if not a.get('@id'):
                a['@id'] = person_id
                changed = True
            elif a['@id'] != person_id and _WP_AUTHOR_ID_RE.search(str(a['@id'])):
                authors[i] = {'@id': person_id}
                changed = True
        if changed and not isinstance(author, list):
            item['author'] = authors[0]
        return changed

    @staticmethod
    def _drop_wp_author_persons(graph, person_id):
        """Remove ``/author/<slug>/`` Person nodes nothing references any more.

        Mutates ``graph`` in place. Returns True if a node was removed.
        """
        refs = set()

        def _collect(obj, top=False):
            if isinstance(obj, dict):
                if not top and set(obj) == {'@id'}:
                    refs.add(obj['@id'])
                for v in obj.values():
                    _collect(v)
            elif isinstance(obj, list):
                for v in obj:
                    _collect(v)

        for node in graph:
            _collect(node, top=True)
        keep = [
            n for n in graph
            if not (
                isinstance(n, dict)
                and n.get('@id') != person_id
                and _WP_AUTHOR_ID_RE.search(str(n.get('@id', '')))
                and any('Person' in str(t) for t in (n.get('@type') if isinstance(n.get('@type'), list) else [n.get('@type')]))
                and n['@id'] not in refs
            )
        ]
        if len(keep) == len(graph):
            return False
        graph[:] = keep
        return True

    def fix_article_entity_links(self, soup, file_path):
        """Tighten Article entity links — audit items M1 + L3.

        M1 — link the article's ``author`` to the canonical Person ``@id`` so
             the post resolves to the same author entity the site already
             declares, not a free-floating name string. (Only when a matching
             Person node is actually present in the graph, so we never emit a
             dangling reference.)
        L3 — attach ``about`` (primary topic) and ``mentions`` (all matched
             topics), each with ``sameAs`` to its Wikipedia/Wikidata record, so
             search and AI engines connect the post to known subject entities.

        Topics are matched from the article's own articleSection + keywords +
        headline against Config.TOPIC_ENTITIES (whole-word). Purely additive and
        idempotent: never overwrites an existing author ``@id`` / ``about`` /
        ``mentions``, and only emits entities we have a verified mapping for.
        """
        canonical_set = {n.lower() for n in PERSON_CANONICAL_NAMES}
        modified = False

        for script in soup.find_all('script', type='application/ld+json'):
            raw = script.string or ''
            if not raw.strip():
                continue
            try:
                data = json.loads(raw)
            except json.JSONDecodeError:
                continue
            graph = (
                data.get('@graph')
                if isinstance(data, dict) and isinstance(data.get('@graph'), list)
                else ([data] if isinstance(data, dict) else None)
            )
            if not graph:
                continue

            # Resolve the canonical Person @id from a top-level Person node,
            # preferring the site-wide "#person" node over a Rank Math
            # /author/<slug>/ Person that carries the same name.
            person_id = None
            for item in graph:
                if not isinstance(item, dict):
                    continue
                t = item.get('@type')
                types = t if isinstance(t, list) else [t]
                if not any('Person' in str(x) for x in types if x):
                    continue
                name = (item.get('name') or '').strip().lower()
                if (not canonical_set or name in canonical_set) and item.get('@id'):
                    if str(item['@id']).endswith('#person'):
                        person_id = item['@id']
                        break
                    person_id = person_id or item['@id']

            block_changed = False
            for item in graph:
                if not self._is_article_node(item):
                    continue

                # ── M1: author → Person @id (only if Person node exists) ─────
                if person_id and self._link_author_to_person(item, person_id):
                    block_changed = True

                # ── L3: about (primary) + mentions (all matched) ─────────────
                keywords = item.get('keywords')
                kw_text = ' '.join(keywords) if isinstance(keywords, list) else (keywords or '')
                section = item.get('articleSection')
                section_text = ' '.join(section) if isinstance(section, list) else (section or '')
                headline = item.get('headline') or ''
                matched = self._match_topic_entities(section_text, kw_text, headline)
                if not matched:
                    continue

                if 'about' not in item:
                    primary = next(
                        (e for term, e in matched
                         if re.search(r'\b' + re.escape(term) + r'\b', section_text, re.IGNORECASE)),
                        matched[0][1],
                    )
                    item['about'] = self._entity_node(primary)
                    block_changed = True
                if 'mentions' not in item:
                    item['mentions'] = [
                        self._entity_node(e) for _, e in matched[:self._MAX_MENTIONS]
                    ]
                    block_changed = True

            if person_id and self._drop_wp_author_persons(graph, person_id):
                block_changed = True

            if block_changed:
                script.string = json.dumps(data, separators=(',', ':'), ensure_ascii=False)
                modified = True

        if modified:
            self.issues_fixed += 1
            print(f"   🔖 Linked article author + topic entities: {file_path.name}")
        return modified

    def fix_person_name(self, soup, file_path):
        """Fix incorrect Person/Organization name 'Jameskilbycouk' → 'James Kilby'.

        Older posts were built before the Rank Math site-name fix and still carry
        the concatenated slug as the name value in JSON-LD.
        """
        import json as _json

        WRONG = 'Jameskilbycouk'
        RIGHT = 'James Kilby'
        modified = False

        def _fix(obj):
            nonlocal modified
            if isinstance(obj, dict):
                if obj.get('name') == WRONG:
                    obj['name'] = RIGHT
                    modified = True
                for val in obj.values():
                    if isinstance(val, (dict, list)):
                        _fix(val)
            elif isinstance(obj, list):
                for item in obj:
                    _fix(item)

        for script in soup.find_all('script', type='application/ld+json'):
            try:
                data = _json.loads(script.string or '')
                before = modified
                _fix(data)
                if modified != before:
                    script.string = _json.dumps(
                        data, ensure_ascii=False, separators=(',', ':')
                    )
            except (_json.JSONDecodeError, TypeError):
                continue

        if modified:
            self.issues_fixed += 1
            print(f"   👤 Fixed Person name (Jameskilbycouk → James Kilby): {file_path.name}")

        return modified

    # URL substring → if any sameAs entry matches this, it gets replaced. The
    # pre-existing JSON-LD linked wordpress.jameskilby.cloud (the private CMS),
    # which is wrong for a public schema graph and leaks internal infrastructure.
    _PERSON_SAMEAS_LEAKS = ('wordpress.jameskilby.cloud',)

    def fix_person_enrichment(self, soup, file_path):
        """Enrich Person entities in JSON-LD @graph with E-E-A-T signals.

        Rank Math emits a bare Person entity (name + url + image) but no
        professional identifiers. Google leans on the entity graph for E-E-A-T
        scoring on technical content — linking the author to GitHub, X, and
        their professional expertise makes them a recognized entity rather
        than a string of text.

        Applied to any Person entity whose name matches Config.PERSON_CANONICAL_NAMES
        (i.e. the site owner — single-author blog). Other Person entries
        (e.g. people mentioned in a quote) are left alone.

        Adds (idempotently):
          - sameAs   — Config.PERSON_SAME_AS (also replaces internal-only links)
          - jobTitle — Config.PERSON_JOB_TITLE
          - knowsAbout — Config.PERSON_KNOWS_ABOUT
          - award      — Config.PERSON_AWARDS

        Doesn't touch existing values that already match — re-run = no-op.
        """
        if not PERSON_CANONICAL_NAMES:
            return False

        canonical_set = {n.lower() for n in PERSON_CANONICAL_NAMES}

        def is_target_person(item):
            if not isinstance(item, dict):
                return False
            t = item.get('@type')
            types = t if isinstance(t, list) else [t]
            if not any('Person' in str(x) for x in types if x):
                return False
            # 'James' stays a canonical name for matching, but a Rank Math
            # /author/<slug>/ Person is a 404 duplicate of #person — giving it
            # the full sameAs graph would declare a second owner entity.
            if _WP_AUTHOR_ID_RE.search(str(item.get('@id', ''))):
                return False
            name = (item.get('name') or '').strip().lower()
            return name in canonical_set

        blocks_modified = 0
        for script in soup.find_all('script', type='application/ld+json'):
            raw = script.string or ''
            if not raw.strip():
                continue
            try:
                data = json.loads(raw)
            except json.JSONDecodeError:
                continue
            graph_items = (
                data.get('@graph') if isinstance(data, dict) and isinstance(data.get('@graph'), list)
                else ([data] if isinstance(data, dict) else None)
            )
            if not graph_items:
                continue

            block_changed = False
            for item in graph_items:
                if not is_target_person(item):
                    continue

                # ── sameAs: replace any leaky entries, then ensure all canonical entries present ──
                current = item.get('sameAs')
                # Normalize: existing string or list of strings
                if isinstance(current, str):
                    current = [current]
                if not isinstance(current, list):
                    current = []
                # Drop leak URLs
                filtered = [
                    u for u in current
                    if isinstance(u, str)
                    and not any(leak in u for leak in self._PERSON_SAMEAS_LEAKS)
                ]
                # Add any canonical URLs that aren't there yet (case-insensitive
                # dedupe so we don't double up if the page already had github.com)
                lc = {u.lower() for u in filtered}
                added = False
                for canonical in PERSON_SAME_AS:
                    if canonical.lower() not in lc:
                        filtered.append(canonical)
                        lc.add(canonical.lower())
                        added = True
                if added or filtered != current:
                    item['sameAs'] = filtered
                    block_changed = True

                # ── jobTitle ───────────────────────────────────────────────
                if PERSON_JOB_TITLE and item.get('jobTitle') != PERSON_JOB_TITLE:
                    if not item.get('jobTitle'):
                        item['jobTitle'] = PERSON_JOB_TITLE
                        block_changed = True

                # ── knowsAbout ─────────────────────────────────────────────
                if PERSON_KNOWS_ABOUT and not item.get('knowsAbout'):
                    item['knowsAbout'] = list(PERSON_KNOWS_ABOUT)
                    block_changed = True

                # ── award ───────────────────────────────────────────────────
                if PERSON_AWARDS and not item.get('award'):
                    item['award'] = (
                        PERSON_AWARDS[0] if len(PERSON_AWARDS) == 1
                        else list(PERSON_AWARDS)
                    )
                    block_changed = True

            if block_changed:
                # Compact serialization — matches Rank Math's emission style.
                script.string = json.dumps(
                    data, separators=(',', ':'), ensure_ascii=False
                )
                blocks_modified += 1

        if blocks_modified:
            self.issues_fixed += 1
            print(f"   🪪 Enriched Person entity (sameAs+jobTitle+knowsAbout+award): {file_path.name}")
        return blocks_modified > 0

    def fix_about_profilepage(self, soup, file_path):
        """Mark the About page up as a ProfilePage about the site's #person.

        Rank Math gives every WP page a WebPage node plus an Article
        (#richSnippet) node. An About page isn't an article; Google's
        recommended type is ProfilePage with mainEntity → the Person, which
        is what links the "james kilby" name query to this page (GSC: ~1.5k
        impressions / 28 d at position 7 with ~1 click). So on
        Config.ABOUT_PAGE_PATH only: WebPage → ProfilePage + mainEntity, and
        drop the Article node that describes the same page. Idempotent.
        """
        if not ABOUT_PAGE_PATH:
            return False
        try:
            rel = '/' + file_path.resolve().relative_to(self.public_dir.resolve()).as_posix()
        except (ValueError, AttributeError):
            return False
        if re.sub(r'index\.html$', '', rel) != ABOUT_PAGE_PATH:
            return False

        def types(node):
            t = node.get('@type')
            return {t} if isinstance(t, str) else set(t or ())

        def ref(value):
            return value.get('@id') if isinstance(value, dict) else value

        changed = False
        for script in soup.find_all('script', type='application/ld+json'):
            try:
                data = json.loads(script.string or '')
            except (json.JSONDecodeError, TypeError):
                continue
            graph = data.get('@graph') if isinstance(data, dict) else None
            if not isinstance(graph, list):
                continue
            nodes = [n for n in graph if isinstance(n, dict)]
            page = next((n for n in nodes if types(n) & {'WebPage', 'ProfilePage'}), None)
            person = next((n for n in nodes if 'Person' in types(n) and n.get('@id')), None)
            if not page or not person:
                continue
            script_changed = False
            if page.get('@type') != 'ProfilePage':
                page['@type'] = 'ProfilePage'
                script_changed = True
            if ref(page.get('mainEntity')) != person['@id']:
                page['mainEntity'] = {'@id': person['@id']}
                script_changed = True
            page_id = page.get('@id')
            kept = [n for n in graph if not (
                isinstance(n, dict) and self._is_article_node(n)
                and page_id and ref(n.get('mainEntityOfPage')) == page_id)]
            if len(kept) != len(graph):
                data['@graph'] = kept
                script_changed = True
            if script_changed:
                script.string = json.dumps(data, ensure_ascii=False, separators=(',', ':'))
                changed = True

        if changed:
            self.issues_fixed += 1
            print(f"   👤 About page marked up as ProfilePage: {file_path}")
        return changed

    def fix_organization_sameas(self, soup, file_path):
        """Mirror Config.PERSON_SAME_AS onto Organization entities so that
        Person.sameAs and Organization.sameAs describe the same identity
        graph.

        Single-author blog: the site (Organization) and the author (Person)
        share the same professional profiles. Misaligned sameAs lists
        (Person has GitHub+X, Organization has GitHub+LinkedIn — the
        Rank Math default) weaken Google's entity reconciliation and
        send mixed signals to AI engines doing author attribution.

        Strategy:
          - Find every Organization-family entity in JSON-LD @graph blocks
          - Drop any sameAs entries pointing at WordPress (private CMS leak)
          - Ensure every URL in PERSON_SAME_AS is present (case-insensitive)
          - Preserve any other existing entries (e.g. company-specific
            profiles a future contributor might add)

        Idempotent.
        """
        if not PERSON_SAME_AS:
            return False

        def is_target_org(item):
            if not isinstance(item, dict):
                return False
            t = item.get('@type')
            types = t if isinstance(t, list) else [t]
            return any(
                isinstance(x, str) and x in ('Organization', 'NewsMediaOrganization')
                for x in types
            )

        blocks_modified = 0
        for script in soup.find_all('script', type='application/ld+json'):
            raw = script.string or ''
            if not raw.strip():
                continue
            try:
                data = json.loads(raw)
            except json.JSONDecodeError:
                continue
            graph_items = (
                data.get('@graph') if isinstance(data, dict) and isinstance(data.get('@graph'), list)
                else ([data] if isinstance(data, dict) else None)
            )
            if not graph_items:
                continue

            block_changed = False

            # Rank Math's identity node is already ["Person","Organization"]
            # @id #person; content_schema_rewriter used to append a second
            # Organization #organization node for the same identity. Drop it
            # and point any reference at #person instead.
            identity = next(
                (n for n in graph_items if is_target_org(n)
                 and str(n.get('@id', '')).endswith('/#person')),
                None,
            )
            if identity is not None and isinstance(data.get('@graph'), list):
                dup_ids = {
                    n['@id'] for n in graph_items
                    if is_target_org(n) and n is not identity
                    and str(n.get('@id', '')).endswith('/#organization')
                }
                if dup_ids:
                    data['@graph'] = graph_items = [
                        n for n in graph_items
                        if not (isinstance(n, dict) and n.get('@id') in dup_ids)
                    ]

                    def _repoint(obj):
                        if isinstance(obj, dict):
                            for k, v in obj.items():
                                if isinstance(v, dict) and set(v) == {'@id'} and v['@id'] in dup_ids:
                                    obj[k] = {'@id': identity['@id']}
                                else:
                                    _repoint(v)
                        elif isinstance(obj, list):
                            for v in obj:
                                _repoint(v)

                    _repoint(graph_items)
                    block_changed = True

            for item in graph_items:
                if not is_target_org(item):
                    continue

                current = item.get('sameAs')
                if isinstance(current, str):
                    current = [current]
                if not isinstance(current, list):
                    current = []

                # Reuse the Person leak-list — both entities should never
                # link the private WordPress CMS.
                filtered = [
                    u for u in current
                    if isinstance(u, str)
                    and not any(leak in u for leak in self._PERSON_SAMEAS_LEAKS)
                ]
                lc = {u.lower() for u in filtered}
                added = False
                for canonical in PERSON_SAME_AS:
                    if canonical.lower() not in lc:
                        filtered.append(canonical)
                        lc.add(canonical.lower())
                        added = True
                if added or filtered != current:
                    item['sameAs'] = filtered
                    block_changed = True

            if block_changed:
                script.string = json.dumps(
                    data, separators=(',', ':'), ensure_ascii=False
                )
                blocks_modified += 1

        if blocks_modified:
            self.issues_fixed += 1
            print(f"   🏢 Aligned Organization.sameAs with Person canonical list: {file_path.name}")
        return blocks_modified > 0

    def fix_og_site_name(self, soup, file_path):
        """Fix og:site_name when it contains the old concatenated slug 'Jameskilbycouk'.

        Some older posts were built before the Rank Math site-name fix and still
        carry the concatenated slug as the og:site_name content value.  This
        parallels fix_person_name() which already fixes the same value inside
        JSON-LD blocks.
        """
        WRONG = 'Jameskilbycouk'
        RIGHT = 'James Kilby'
        modified = False

        tag = soup.find('meta', property='og:site_name')
        if tag and tag.get('content', '') == WRONG:
            tag['content'] = RIGHT
            modified = True

        if modified:
            self.issues_fixed += 1
            print(f"   🏷️  Fixed og:site_name (Jameskilbycouk → James Kilby): {file_path.name}")

        return modified

    def fix_twitter_attribution(self, soup, file_path):
        """Ensure every page with a twitter:card also emits twitter:site and
        twitter:creator pointing at Config.TWITTER_HANDLE.

        Rank Math's default doesn't include twitter:site / twitter:creator,
        which means X/Twitter previews show the link target text but no
        attribution to the author. With these tags, the card shows the
        author's @ handle and (where rendered) the author's avatar.

        Single-author blog → site and creator are the same handle; no
        per-post variance needed.

        Only fires on pages that have twitter:card — pages without any
        Twitter card meta aren't expected to render previews and we don't
        want to introduce orphan tags.
        """
        if not TWITTER_HANDLE:
            return False

        twitter_card = soup.find('meta', attrs={'name': 'twitter:card'})
        if not twitter_card:
            return False

        modified = False

        for prop_name in ('twitter:site', 'twitter:creator'):
            existing = soup.find('meta', attrs={'name': prop_name})
            if existing:
                # Already set to the right value? skip
                if (existing.get('content') or '').strip() == TWITTER_HANDLE:
                    continue
                existing['content'] = TWITTER_HANDLE
                modified = True
            else:
                # Insert right after twitter:card so all twitter:* tags
                # stay grouped — easier to eyeball in view-source
                new_tag = soup.new_tag(
                    'meta',
                    attrs={'name': prop_name, 'content': TWITTER_HANDLE},
                )
                twitter_card.insert_after(new_tag)
                modified = True

        if modified:
            self.issues_fixed += 1
            print(f"   🐦 Added twitter:site/twitter:creator ({TWITTER_HANDLE}): {file_path.name}")
        return modified

    def fix_wordpress_host_leak(self, soup, file_path):
        """Strip vestigial references to the private WordPress host from the
        generated HTML.

        Three distinct leaks survive Rank Math + the pipeline's canonical-URL
        rewriter:

        1. oEmbed discovery <link> tags in <head>:
              <link rel="alternate" type="application/json+oembed"
                    href="/wp-json/oembed/1.0/embed?url=https%3A%2F%2F<wp>%2F...">
              <link rel="alternate" type="application/xml+oembed"  href="...">
           These point at /wp-json/oembed/... — a WordPress-only endpoint
           that doesn't exist on the static site, so the links are broken
           regardless. Strip them entirely.

        2. Gutenberg block-editor internal-link metadata:
              <a data-id="https://<wp>/2026/03/foo/" data-type="link"
                 href="/2026/03/foo/">…</a>
           Visible href is already the canonical jameskilby.co.uk URL; the
           data-id is just internal block tracking. Rewrite host → target.

        3. Defensive sweep: any other attribute containing the literal WP
           hostname (raw or URL-encoded — dots aren't url-encoded, so the
           literal string match catches both forms).

        Single-pass over the soup, attributes only (text nodes left alone —
        if a post mentions the host literally in prose, that's the author's
        intent).

        Idempotent.
        """
        if not WP_HOST or not TARGET_HOST or WP_HOST == TARGET_HOST:
            return False

        modified = False

        # ── 1. Strip WordPress /wp-json/ discovery <link> tags ────────────
        # Two flavours, both pointing at /wp-json/ which 404s on the static
        # site (the worker has no wp-json route):
        #   • oEmbed:  <link rel="alternate" type="application/json+oembed" …>
        #   • REST API: <link rel="alternate" type="application/json"
        #               href="/wp-json/wp/v2/posts/N" title="JSON">
        # The real JSON mirror is /api/posts/<slug>.json (discoverable via
        # llms.txt), so both are dead links and a WordPress fingerprint. The
        # legitimate RSS alternate (/feed/index.xml) has no /wp-json/ in its
        # href and is left untouched.
        for link in list(soup.find_all('link', rel='alternate')):
            link_type = (link.get('type') or '').lower()
            href = link.get('href') or ''
            if 'oembed' in link_type or '/wp-json/' in href:
                link.decompose()
                modified = True

        # ── 2 + 3. Rewrite WP_HOST → TARGET_HOST in all attribute values ─
        # Fast-path gate: only walk the soup if the marker is present at all.
        if WP_HOST in str(soup):
            for tag in soup.find_all(True):
                changed = False
                for attr, value in list(tag.attrs.items()):
                    if isinstance(value, str):
                        if WP_HOST in value:
                            tag[attr] = value.replace(WP_HOST, TARGET_HOST)
                            changed = True
                    elif isinstance(value, list):
                        new_list = [
                            (v.replace(WP_HOST, TARGET_HOST)
                             if isinstance(v, str) and WP_HOST in v else v)
                            for v in value
                        ]
                        if new_list != value:
                            tag[attr] = new_list
                            changed = True
                if changed:
                    modified = True

        if modified:
            self.issues_fixed += 1
            print(f"   🧹 Stripped {WP_HOST} leakage: {file_path.name}")
        return modified

    def fix_malformed_stylesheet_attr(self, soup, file_path):
        """Remove the bogus stylesheet'\"=\"\" attribute injected by WPO-Minify.

        The WPO-Minify WordPress plugin emits CSS preload <link> tags with an
        onload handler that uses single quotes inside a double-quoted attribute
        value:

            <link … onload="this.onload=null;this.rel='stylesheet'" rel="preload">

        When BeautifulSoup's html.parser encounters this it sometimes serialises
        a spurious attribute literal  stylesheet'"=""  into the output.  That
        bogus attribute makes the <link> invalid HTML and can confuse Googlebot's
        renderer, preventing correct CSS application during crawl.

        This method strips any attribute whose name matches that pattern from
        every <link> tag in the page.
        """
        import re as _re
        # The actual attribute key BeautifulSoup stores is  stylesheet'"
        # (literal single-quote + double-quote suffix).  Match any key that
        # starts with "stylesheet" and contains at least one quote character.
        BOGUS_PATTERN = _re.compile(r"^stylesheet['\"]", _re.IGNORECASE)
        modified = False

        for tag in soup.find_all('link'):
            # tag.attrs is a dict; iterate over a copy so we can mutate safely
            bogus_keys = [k for k in list(tag.attrs.keys()) if BOGUS_PATTERN.match(str(k))]
            for k in bogus_keys:
                del tag.attrs[k]
                modified = True

        if modified:
            self.issues_fixed += 1
            print(f"   🔗 Removed bogus stylesheet attribute from <link> tags: {file_path.name}")

        return modified

    def fix_og_absolute_urls(self, soup, file_path):
        """Ensure og:image, og:url, and twitter:image use absolute URLs.

        Social platforms require absolute https:// URLs for link previews.
        Relative paths like /wp-content/uploads/... produce broken previews
        on Facebook, Twitter/X, LinkedIn, and Slack.
        """
        modified = False
        # Open Graph meta tags with property attribute
        OG_URL_PROPS = {'og:image', 'og:image:secure_url', 'og:url'}
        for meta in soup.find_all('meta', property=lambda p: p in OG_URL_PROPS):
            content = meta.get('content', '')
            if content.startswith('/'):
                meta['content'] = f"{TARGET_DOMAIN}{content}"
                modified = True

        # Twitter Card meta tags with name attribute
        for meta in soup.find_all('meta', attrs={'name': 'twitter:image'}):
            content = meta.get('content', '')
            if content.startswith('/'):
                meta['content'] = f"{TARGET_DOMAIN}{content}"
                modified = True

        if modified:
            self.issues_fixed += 1
            print(f"   🔗 Fixed relative og:image/og:url to absolute: {file_path.name}")

        return modified


def main():
    """Main entry point"""
    if len(sys.argv) > 1:
        public_dir = sys.argv[1]
    else:
        public_dir = 'public'

    fixer = SEOFixer(public_dir)
    errors = fixer.process_all_files()

    # Non-zero so a crashing fix is visible; validate_seo is still the gate
    # that decides whether the output is fit to deploy.
    sys.exit(1 if errors else 0)


if __name__ == '__main__':
    main()
