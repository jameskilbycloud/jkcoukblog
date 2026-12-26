#!/usr/bin/env python3
"""
Incremental Builder - Only regenerate changed content
Massive time savings by tracking what's already been built
"""

import ast
import json
import hashlib
import re
import threading
from pathlib import Path
from datetime import datetime, timedelta, timezone

# Matches individual post URLs: /YYYY/MM/slug/ or /YYYY/MM/slug (slug must be non-empty)
# Distinguishes posts from monthly archives (/YYYY/MM/) and year archives (/YYYY/).
# The trailing slash is optional so both canonical and non-canonical forms are handled.
_POST_URL_RE = re.compile(r'^/\d{4}/\d{2}/[^/]+')


class WordPressListingError(RuntimeError):
    """A WP REST collection could not be listed completely."""

class IncrementalBuilder:
    # Code whose contents determine the generated HTML: the generator and
    # every local module it imports, directly or not (config.py included).
    # The cache only says "this WordPress content was already rendered" — if
    # the code that renders it changes, every cached page is potentially
    # stale, so any change here invalidates the whole cache and forces a full
    # rebuild. Following the imports means a change to a helper module (the
    # header/footer chrome, the head optimisations…) counts too.
    FINGERPRINT_ROOT = 'wp_to_static_generator.py'

    # Overlap subtracted from the stored watermark when querying WordPress,
    # absorbing clock skew between the runner and the WP host. Re-fetching a
    # few recently-modified posts is cheap — has_changed()'s content-hash
    # check skips regeneration when nothing actually changed.
    WATERMARK_OVERLAP = timedelta(minutes=5)

    def __init__(self, cache_file='.build-cache.json'):
        self.cache_file = Path(cache_file)
        # mark_processed() is called from ThreadPoolExecutor workers in
        # wp_to_static_generator.py — guard all cache mutation/serialisation.
        self._lock = threading.Lock()
        # Watermark for the NEXT build's modified_after filter. Captured at
        # construction (before any posts are fetched), NOT at finalize time —
        # a post edited in WordPress while the 10–40 min build is running is
        # older than an end-of-build stamp, so the next incremental run would
        # have skipped it forever. UTC with explicit offset so runner/WP
        # timezone or DST divergence can't shift the window.
        self._build_started_at = datetime.now(timezone.utc)
        self.cache = self._load_cache()
        self._check_environment_fingerprint()

    @staticmethod
    def generator_modules(script_dir, root):
        """The root script plus every module in script_dir it imports, transitively."""
        local = {p.stem for p in script_dir.glob('*.py')}
        seen, todo = set(), [Path(root).stem]
        while todo:
            name = todo.pop()
            if name in seen:
                continue
            seen.add(name)
            try:
                tree = ast.parse((script_dir / f'{name}.py').read_bytes())
            except (OSError, SyntaxError):
                continue
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    found = [alias.name for alias in node.names]
                elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
                    found = [node.module]
                else:
                    continue
                todo += [f.split('.')[0] for f in found if f.split('.')[0] in local]
        return sorted(f'{name}.py' for name in seen)

    def _environment_fingerprint(self):
        """Hash the generator code + config that shape the rendered output."""
        h = hashlib.blake2b(digest_size=16)
        script_dir = Path(__file__).resolve().parent
        for name in self.generator_modules(script_dir, self.FINGERPRINT_ROOT):
            h.update(name.encode() + b'\0')
            try:
                h.update((script_dir / name).read_bytes())
            except OSError:
                h.update(f'missing:{name}'.encode())
        return h.hexdigest()

    def _check_environment_fingerprint(self):
        """Invalidate the cache when the generator or a module it imports changed."""
        fingerprint = self._environment_fingerprint()
        cached = self.cache.get('environment_fingerprint')
        if cached != fingerprint:
            had_entries = bool(self.cache['posts'] or self.cache['pages'])
            if cached is not None or had_entries:
                print("♻️  generator code changed since last build — "
                      "clearing build cache, this build will be full")
                self.cache = self._empty_cache()
        self.cache['environment_fingerprint'] = fingerprint


    def _load_cache(self):
        """Load build cache from disk"""
        if self.cache_file.exists():
            try:
                return json.loads(self.cache_file.read_text())
            except (json.JSONDecodeError, IOError) as e:
                print(f"⚠️  Failed to load cache, starting fresh: {e}")
                return self._empty_cache()
        return self._empty_cache()
    
    def _empty_cache(self):
        """Create empty cache structure"""
        return {
            'posts': {},
            'pages': {},
            'assets': {},
            'last_build_time': None,
            'last_full_build': None
        }
    
    def _save_cache(self):
        """Save build cache to disk"""
        try:
            with self._lock:
                serialized = json.dumps(self.cache, indent=2)
            self.cache_file.write_text(serialized)
        except IOError as e:
            print(f"⚠️  Failed to save cache: {e}")
    
    def _hash_content(self, content):
        """Create hash of content for change detection.

        Uses BLAKE2b (16-byte digest) instead of MD5 — faster in CPython and
        collision-resistant, which matters if the cache file is ever inspected
        or compared across machines.
        """
        if isinstance(content, str):
            content = content.encode('utf-8')
        return hashlib.blake2b(content, digest_size=16).hexdigest()
    
    def has_changed(self, url, content_hash, modified_date):
        """Check if content needs regeneration"""
        cache_type = self._get_cache_type(url)
        
        if url not in self.cache[cache_type]:
            return True
        
        cached = self.cache[cache_type][url]
        return (
            cached.get('hash') != content_hash or
            cached.get('modified') != modified_date
        )
    
    def _get_cache_type(self, url):
        """Determine cache type based on URL.

        WordPress post URLs follow /YYYY/MM/slug/ — they always end with '/'
        so the old check ``not url.endswith('/')`` never matched them.  The
        regex correctly identifies posts while leaving monthly archives
        (/YYYY/MM/), year archives (/YYYY/), and other pages in 'pages'.
        """
        if '/category/' in url or '/tag/' in url:
            return 'pages'  # Archive pages
        if _POST_URL_RE.match(url):
            return 'posts'  # Individual posts: /YYYY/MM/slug/
        return 'pages'  # Home, WP pages, archives, etc.
    
    def _modified_after_param(self, last_build):
        """Watermark minus WATERMARK_OVERLAP, as ISO8601 for modified_after.

        Legacy caches hold naive local-time stamps (pre-UTC fix) — treat
        those as runner-local so the one build that straddles the change
        behaves exactly as before.
        """
        try:
            stamp = datetime.fromisoformat(last_build)
        except (ValueError, TypeError):
            return last_build
        if stamp.tzinfo is None:
            stamp = stamp.astimezone()
        return (stamp - self.WATERMARK_OVERLAP).isoformat()

    def _fetch_paginated(self, session, endpoint, params):
        """Every item from a paginated WP REST collection.

        Stops at the last page (an empty page, or the HTTP 400 WordPress
        returns for a page number past the end). Any other failure raises
        WordPressListingError instead of returning what was fetched so far:
        a partial list is indistinguishable from "nothing else changed", and
        finalize_build() would then advance the watermark past posts this
        build never saw, so they stayed stale until the next full rebuild.
        """
        items = []
        page = 1
        while True:
            try:
                response = session.get(
                    endpoint, params={**params, 'page': page}, timeout=30
                )
            except Exception as e:
                raise WordPressListingError(f'{endpoint} page {page}: {e}') from e
            if response.status_code == 400 and page > 1:
                break  # rest_post_invalid_page_number: past the last page
            if response.status_code != 200:
                raise WordPressListingError(
                    f'{endpoint} page {page}: HTTP {response.status_code}'
                )
            batch = response.json()
            if not batch:
                break
            items.extend(batch)
            total_pages = response.headers.get('X-WP-TotalPages')
            if total_pages and total_pages.isdigit() and page >= int(total_pages):
                break
            page += 1
        return items

    def _is_first_build(self):
        cached_count = len(self.cache.get('posts', {})) + len(self.cache.get('pages', {}))
        return not self.cache.get('last_build_time') or cached_count == 0

    def _changed_since_last_build(self, session, wp_url, kind):
        """Published `kind` ('posts' or 'pages') modified since the last
        build, or all of them on a first build."""
        params = {'per_page': 100, 'status': 'publish'}
        if not self._is_first_build():
            params['modified_after'] = self._modified_after_param(
                self.cache['last_build_time']
            )
        return self._fetch_paginated(session, f'{wp_url}/wp-json/wp/v2/{kind}', params)

    def get_changed_posts(self, session, wp_url):
        """Posts modified since the last build (all posts on a first build)."""
        if self._is_first_build():
            print("📦 First build - processing all posts")
        else:
            print(f"🔄 Incremental build - checking posts modified since "
                  f"{self.cache['last_build_time']}")
        posts = self._changed_since_last_build(session, wp_url, 'posts')
        if not self._is_first_build():
            print(f"📊 Incremental build: {len(posts)} changed posts")
        return posts

    def get_changed_pages(self, session, wp_url):
        """Pages modified since the last build (all pages on a first build)."""
        pages = self._changed_since_last_build(session, wp_url, 'pages')
        if pages and not self._is_first_build():
            print(f"📊 Incremental build: {len(pages)} changed pages")
        return pages

    def mark_processed(self, url, content_hash, modified_date):
        """Mark content as processed (thread-safe — called from worker threads)"""
        cache_type = self._get_cache_type(url)

        with self._lock:
            self.cache[cache_type][url] = {
                'hash': content_hash,
                'modified': modified_date,
                'processed': datetime.now().isoformat()
            }
    
    def should_rebuild_archives(self):
        """Determine if archive pages (categories, tags, home) need rebuild"""
        # Always rebuild archives if posts changed
        # Or if it's been more than a day since last full build
        last_full = self.cache.get('last_full_build')
        
        if not last_full:
            return True
        
        try:
            last_full_date = datetime.fromisoformat(last_full)
            if last_full_date.tzinfo is None:
                # Legacy naive local-time stamp — anchor it before comparing
                # against the aware UTC clock (naive - aware raises TypeError,
                # which used to force an archive rebuild every run).
                last_full_date = last_full_date.astimezone()
            days_since = (datetime.now(timezone.utc) - last_full_date).days
            return days_since >= 1
        except (ValueError, TypeError):
            return True
    
    def finalize_build(self, is_full_build=False, advance_watermark=True):
        """Mark build complete and save cache.

        Stamps the build START time (see __init__), not now() — anything
        modified in WordPress after fetching began, including during the
        build itself, stays newer than the watermark and is picked up by
        the next incremental run.

        advance_watermark=False keeps the previous watermark: used when some
        URLs failed to fetch, so the next build asks WordPress for the same
        window again instead of skipping the posts this one missed.
        """
        if not advance_watermark:
            self._save_cache()
            print(f"💾 Build cache saved to {self.cache_file} "
                  f"(watermark held at {self.cache.get('last_build_time') or 'none'})")
            return

        self.cache['last_build_time'] = self._build_started_at.isoformat()

        if is_full_build:
            self.cache['last_full_build'] = self._build_started_at.isoformat()

        self._save_cache()
        print(f"💾 Build cache saved to {self.cache_file}")
    
    def get_stats(self):
        """Get cache statistics"""
        return {
            'posts_cached': len(self.cache['posts']),
            'pages_cached': len(self.cache['pages']),
            'assets_cached': len(self.cache['assets']),
            'last_build': self.cache.get('last_build_time'),
            'last_full_build': self.cache.get('last_full_build')
        }
    
    def clear_cache(self):
        """Clear all cache data (force full rebuild)"""
        self.cache = self._empty_cache()
        self._save_cache()
        print("🗑️  Build cache cleared - next build will be full")
    
    def remove_stale_entries(self, current_urls):
        """Remove cache entries for URLs that no longer exist"""
        removed = 0

        with self._lock:
            for cache_type in ['posts', 'pages']:
                cached_urls = list(self.cache[cache_type].keys())
                for url in cached_urls:
                    if url not in current_urls:
                        del self.cache[cache_type][url]
                        removed += 1
        
        if removed > 0:
            print(f"🧹 Removed {removed} stale cache entries")
            self._save_cache()
        
        return removed
