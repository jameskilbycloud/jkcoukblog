#!/usr/bin/env python3
"""
Subset woff2 fonts to the characters actually used in rendered HTML.

The six self-hosted fonts ship full-size and are discovered by the
browser the instant `brutalist-theme.css` parses (the @font-face block is
inlined at the top of the stylesheet). On mobile this puts ~360 KB of
WOFF2 onto the LCP critical path — even with `font-display: optional`
the bytes are still fetched, they just don't end up rendered if late.

Per-font subsetting drops each to ~10–30 KB by keeping only the glyphs
that appear under that font's CSS selectors across every generated HTML
file, plus an ASCII printable + common typography safety pad so future
content additions don't render .notdef boxes.

How it works
------------
1. For every FontSpec in FONT_SPECS:
   a. Restore the deployed font from its source-of-truth master so we
      always operate on a fully-glyph font (idempotent: re-running
      against a previously-subsetted output would compound the strip
      and eventually leave us with nothing).
   b. Walk every *.html under site_dir and collect characters from the
      elements styled with this font (heading tags, monospace selectors,
      nav classes, etc.).
   c. Union with the safety pad and feed to fontTools' Subsetter.
   d. Write the subset woff2 back over the deployed file.

2. Anton is the original (preloaded) subset target — kept on the LCP path
   so its full Latin range is overkill. JetBrains Mono 400/700 and Space
   Grotesk 500/700 were added in June 2026 to reclaim ~310 KB on mobile
   that was sitting on the critical-request chain. Space Grotesk 400
   (body, preloaded) followed in November 2026: 69 KB → ~12 KB with a
   Latin-1 + punctuation pad over every character in <body>.

Idempotent: outputs are written over the inputs, and each run begins by
restoring from the master so the in-place edit is safe across rebuilds.

Masters: the full fonts in scripts/assets/fonts/. The generator copies
that folder into the site unchanged, and this script subsets the copy in
place, so the repo's files stay full. (There used to be a second, identical
set under scripts/fonts/; one copy is enough.) To add a font, put the full
woff2 in scripts/assets/fonts/ and add a FontSpec.

Dependencies: fonttools[woff] (already pinned in requirements.txt for
the og:image generator).

Usage:
    python3 scripts/subset_fonts.py [site_dir]
"""

import hashlib
import json
import shutil
import sys
from dataclasses import dataclass, field
from pathlib import Path
from bs4 import BeautifulSoup

# Records which master + character set produced each deployed subset, so a
# rebuild with both unchanged can skip the work. Sits under the site tree so
# it travels with the incremental seed from public/.
_CACHE_REL = 'assets/fonts/.subset-cache.json'

# Per-page scan results: each page's content hash and the characters every
# font's selectors found in it, so the next build only parses pages whose
# bytes changed. Travels with the seed like _CACHE_REL. Bump the version when
# the scan's logic changes in a way the signature below can't see.
_PAGES_REL = 'assets/fonts/.subset-pages.json'
_PAGES_VERSION = 1

try:
    from fontTools.subset import Subsetter, Options
    from fontTools.ttLib import TTFont
    _DEPS_OK = True
    _DEPS_ERROR = None
except ImportError as e:
    _DEPS_OK = False
    _DEPS_ERROR = str(e)


# ─────────────────────────── safety pads ────────────────────────────
# Standard ASCII printable (covers letters, digits, common punctuation).
ASCII_PRINTABLE = ''.join(chr(c) for c in range(0x20, 0x7F))
# Typography characters that might land in future content even if they
# aren't currently used. Adding ~30 of these costs <2 KB and saves the
# subset-output from rendering smart quotes / em-dashes / ellipsis as
# .notdef boxes when a future post adds a stray Unicode punctuation.
TYPO_PAD = "'\"…–—·•‘’“”«»"
# Body-text pads: all of Latin-1 Supplement (accented names, £, ×, °) and
# the General Punctuation block plus common currency/arrows, so the body
# subset covers anything a post is likely to type, not just what's live now.
LATIN1_PAD = ''.join(chr(c) for c in range(0xA0, 0x100))
PUNCT_PAD = ''.join(chr(c) for c in range(0x2010, 0x2070)) + '€™←→↑↓'
# Common code glyphs that aren't in standard ASCII printable. Useful for
# any monospace font subset where future code might use them.
CODE_PAD = "→←↑↓⇒⇐⇔≈≠≤≥≡∞±°²³¬"


@dataclass
class FontSpec:
    """One self-hosted font's subset configuration.

    Attributes
    ----------
    label
        Human-readable name for log output.
    target_rel
        Path of the deployed font under `site_dir`, relative.
    master_rel
        Path of the un-subsetted source-of-truth font from the repo root
        (under scripts/assets/fonts/).
    tag_selectors
        HTML tag names whose text contributes to the character pool.
    class_selectors
        CSS class selectors (BS4 .select-style strings) whose text
        contributes to the pool. Prefix with `.` for class, leave bare
        for descendant patterns like 'pre code'.
    safety_pad
        Characters always kept regardless of scan results.
    """

    label: str
    target_rel: str
    master_rel: str
    tag_selectors: tuple = ()
    class_selectors: tuple = ()
    safety_pad: str = ASCII_PRINTABLE + TYPO_PAD


# ───────────────────────────── fonts ────────────────────────────────
# Each FontSpec is processed independently — order doesn't matter for
# correctness but the log reads top-to-bottom in this order.
FONT_SPECS = (
    # Anton — preloaded, used for all heading text + a few UI labels.
    # See brutalist-theme.css line ~67. Original subset target.
    FontSpec(
        label='Anton 400',
        target_rel='assets/fonts/anton-v27-latin-400.woff2',
        master_rel='scripts/assets/fonts/anton-v27-latin-400.woff2',
        tag_selectors=('h1', 'h2', 'h3', 'h4', 'h5', 'h6'),
        class_selectors=(
            '.site-title', '.entry-title',
            '.jkr-eyebrow', '.jkr-topic-count',
            # .jkr-headline is the visible editorial headline — a <p> in Anton,
            # so it needs an explicit selector (not covered by the h1 tags).
            '.jkr-headline',
            # Slim-footer wordmark (Anton).
            '.jk-footer-name',
        ),
    ),

    # JetBrains Mono 400 — code blocks + monospace UI labels (hero
    # category chips, hero meta line, terminal-style branding).
    # Includes a code-glyph safety pad so future code snippets using
    # arrow operators, ≤, etc. don't render as .notdef.
    FontSpec(
        label='JetBrains Mono 400',
        target_rel='assets/fonts/jetbrainsmono-v24-latin-400.woff2',
        master_rel='scripts/assets/fonts/jetbrainsmono-v24-latin-400.woff2',
        tag_selectors=('code', 'pre', 'kbd', 'samp'),
        class_selectors=(
            '.wp-block-code',
            '.jkr-hero-cats', '.jkr-hero-cats span',
            '.jkr-hero-meta',
            # Homepage top band (Option B): strap, filter and stats ribbon all
            # render in JetBrains Mono.
            '.jkr-strap', '.jkr-filter', '.jkr-filter-label', '.jkr-ribbon',
            # Header brand subline + slim-footer copyright line.
            '.jk-brand-sub', '.jk-footer-copy',
        ),
        # '●' (U+25CF) the ribbon live marker; '©' (U+00A9) the footer copyright
        # — both outside ASCII, kept so they don't fall back to system mono.
        safety_pad=ASCII_PRINTABLE + TYPO_PAD + CODE_PAD + '●©',
    ),

    # JetBrains Mono 700 — hero "LATEST" badge plus any bold inside
    # code blocks. Smallest character set on the site — the badge text
    # is hard-coded and meta labels rarely render in 700.
    FontSpec(
        label='JetBrains Mono 700',
        target_rel='assets/fonts/jetbrainsmono-v24-latin-700.woff2',
        master_rel='scripts/assets/fonts/jetbrainsmono-v24-latin-700.woff2',
        class_selectors=(
            '.jkr-hero-badge',
        ),
        safety_pad=ASCII_PRINTABLE + TYPO_PAD + CODE_PAD,
    ),

    # Space Grotesk 500 — primary navigation menu items + dropdown
    # links. Small character set (menu labels only) so the subset
    # comes out tight.
    FontSpec(
        label='Space Grotesk 500',
        target_rel='assets/fonts/spacegrotesk-v22-latin-500.woff2',
        master_rel='scripts/assets/fonts/spacegrotesk-v22-latin-500.woff2',
        class_selectors=(
            '.main-navigation a', '.menu-item a', '.nav-menu a',
            '.dropdown-nav-toggle',
        ),
    ),

    # Space Grotesk 700 — bold body text (<strong>, <b>, anything CSS-
    # styled to 700). Wider character set than the 500-weight but still
    # much narrower than body 400 — most posts don't have huge amounts
    # of bold prose.
    FontSpec(
        label='Space Grotesk 700',
        target_rel='assets/fonts/spacegrotesk-v22-latin-700.woff2',
        master_rel='scripts/assets/fonts/spacegrotesk-v22-latin-700.woff2',
        tag_selectors=('strong', 'b'),
        class_selectors=(
            '.skip-link',
        ),
    ),

    # Space Grotesk 400 — body text, preloaded on every page. Was left at
    # the full 69 KB on the theory that body text needs the whole Latin set;
    # in practice the site uses ~100 distinct glyphs and the subset with a
    # Latin-1 + punctuation pad is ~12 KB. Scanning <body> over-collects
    # (code, chrome) rather than risk missing body characters.
    FontSpec(
        label='Space Grotesk 400',
        target_rel='assets/fonts/spacegrotesk-v22-latin-400.woff2',
        master_rel='scripts/assets/fonts/spacegrotesk-v22-latin-400.woff2',
        tag_selectors=('body',),
        safety_pad=ASCII_PRINTABLE + TYPO_PAD + LATIN1_PAD + PUNCT_PAD,
    ),
)


def collect_chars_for_specs(site_dir: Path, specs, page_cache: dict | None = None,
                            stats: dict | None = None) -> dict:
    """Return {spec.target_rel: char set} over every HTML file in site_dir.

    Each page is parsed once for all specs. With `page_cache` (a dict from
    _load_page_cache, updated in place) a page whose bytes hash the same as
    last build reuses its stored characters instead of being parsed: the
    characters a page contributes depend only on its bytes, the selectors and
    the parser, and the cache is discarded when the latter two change (see
    _scan_signature). Pages no longer on disk drop out of the cache.

    `stats`, if given, gets 'pages' and 'scanned' counts.
    """
    collected = {spec.target_rel: set() for spec in specs}
    combined = {spec.target_rel: _combined_selector(spec) for spec in specs}
    targets = [spec.target_rel for spec in specs]
    pages = page_cache.setdefault('pages', {}) if page_cache is not None else None
    seen, scanned = set(), 0

    for f in sorted(site_dir.rglob('*.html')):
        try:
            raw = f.read_bytes()
        except Exception as e:
            print(f"   ⚠️  Skipping unreadable {f}: {e}")
            continue
        rel = f.relative_to(site_dir).as_posix()
        seen.add(rel)
        digest = hashlib.blake2b(raw, digest_size=16).hexdigest()

        entry = pages.get(rel) if pages is not None else None
        if entry and entry.get('hash') == digest and all(t in entry['chars'] for t in targets):
            for t in targets:
                collected[t].update(entry['chars'][t])
            continue

        scanned += 1
        soup = BeautifulSoup(raw.decode('utf-8', errors='ignore'), 'html.parser')
        page_chars = {}
        for spec in specs:
            chars = set()
            for tag in spec.tag_selectors:
                for el in soup.find_all(tag):
                    chars.update(el.get_text())
            # One selector list per spec: the tree is walked once, not once per
            # selector. An element matched by several selectors is returned
            # once; the character set is the same either way.
            if combined[spec.target_rel]:
                for el in soup.select(combined[spec.target_rel]):
                    chars.update(el.get_text())
            page_chars[spec.target_rel] = ''.join(sorted(chars))
            collected[spec.target_rel] |= chars
        if pages is not None:
            pages[rel] = {'hash': digest, 'chars': page_chars}

    if pages is not None:
        for rel in set(pages) - seen:
            del pages[rel]
    if stats is not None:
        stats.update(pages=len(seen), scanned=scanned)
    return collected


def _scan_signature(specs) -> str:
    """What a page's scan result depends on besides the page itself."""
    import soupsieve
    import bs4
    h = hashlib.blake2b(digest_size=16)
    h.update(json.dumps({
        'version': _PAGES_VERSION,
        'bs4': bs4.__version__,
        'soupsieve': soupsieve.__version__,
        'specs': [[s.target_rel, list(s.tag_selectors), list(s.class_selectors)]
                  for s in specs],
    }, sort_keys=True).encode('utf-8'))
    return h.hexdigest()


def _load_page_cache(site_dir: Path, specs) -> dict:
    """The stored per-page scan, or an empty one if absent, unreadable or
    made with different selectors / parser versions."""
    signature = _scan_signature(specs)
    empty = {'signature': signature, 'pages': {}}
    path = site_dir / _PAGES_REL
    try:
        stored = json.loads(path.read_text(encoding='utf-8'))
    except FileNotFoundError:
        return empty
    except Exception as e:
        print(f"   ⚠️  Ignoring unreadable page cache ({e}); scanning every page")
        return empty
    if not isinstance(stored, dict) or stored.get('signature') != signature:
        return empty
    # Stored compactly: each distinct character string once in 'sets', pages
    # refer to it by index.
    sets = stored.get('sets', [])
    try:
        pages = {rel: {'hash': e['hash'],
                       'chars': {t: sets[i] for t, i in e['chars'].items()}}
                 for rel, e in stored.get('pages', {}).items()}
    except (KeyError, IndexError, TypeError, AttributeError):
        return empty
    return {'signature': signature, 'pages': pages}


def _save_page_cache(site_dir: Path, page_cache: dict) -> None:
    sets, index = [], {}
    pages = {}
    for rel, e in sorted(page_cache.get('pages', {}).items()):
        refs = {}
        for t, chars in e['chars'].items():
            if chars not in index:
                index[chars] = len(sets)
                sets.append(chars)
            refs[t] = index[chars]
        pages[rel] = {'hash': e['hash'], 'chars': refs}
    path = site_dir / _PAGES_REL
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({'signature': page_cache['signature'],
                                    'sets': sets, 'pages': pages},
                                   separators=(',', ':'), sort_keys=True),
                        encoding='utf-8')
    except Exception as e:
        print(f"⚠️  Could not write font page cache: {e}")


_SELECTOR_CHECK_DOC = BeautifulSoup('<html><body></body></html>', 'html.parser')


def _combined_selector(spec: FontSpec) -> str:
    """spec.class_selectors joined into one selector list.

    A selector with bad syntax would make the whole list fail, so each is
    checked once up front and a bad one is left out with a warning (its
    characters are then missing from the subset and render as .notdef boxes,
    unless another selector covers them).
    """
    good = []
    for sel in spec.class_selectors:
        try:
            _SELECTOR_CHECK_DOC.select(sel)
        except Exception as e:
            print(f"   ⚠️  Selector {sel!r} failed ({e}) — its glyphs "
                  f"will be missing from the subset unless covered "
                  f"by another selector")
            continue
        good.append(sel)
    return ', '.join(good)


def _collect_chars(site_dir: Path, spec: FontSpec) -> set:
    """Single-spec wrapper, kept for standalone use and tests."""
    return collect_chars_for_specs(site_dir, [spec])[spec.target_rel]


def _subset_font(font_path: Path, characters: str) -> dict:
    """Run fontTools' Subsetter against `font_path` in-place.

    Returns a dict with before/after sizes plus retained glyph count.
    Raises if fontTools can't open the file.
    """
    before = font_path.stat().st_size

    # recalcTimestamp=False pins the OpenType head.modified field. fontTools
    # otherwise stamps "now" on save, so a rebuild with an identical glyph set
    # produced a byte-different woff2: same 11,592 bytes, same 142 glyphs,
    # only head.modified moved (3869108660 → 3869141786 across two deploys).
    #
    # That cost more than a noisy diff. All five fonts landed in every deploy
    # commit with their .br/.gz sidecars, and because the static-asset purge
    # gate keys on `assets/fonts/*.woff2` appearing in the diff, every deploy
    # also fired a Cloudflare edge purge for fonts that were byte-equivalent.
    font = TTFont(str(font_path), recalcTimestamp=False)
    options = Options()
    # Output flavour: keep woff2 so the served URL doesn't need to change
    # and the existing <link rel=preload as=font type=font/woff2> remains
    # valid. Brotli is needed for woff2 (re)compression, pulled by the
    # fonttools[woff] extra.
    options.flavor = 'woff2'
    # Layout features we definitely want to keep so kerning + ligatures
    # still work on the survivors.
    options.layout_features = ['*']
    # Drop name-table entries to save a tiny amount (font name still
    # readable but tools-only metadata gone).
    options.name_IDs = ['*']
    options.name_legacy = True

    subsetter = Subsetter(options=options)
    subsetter.populate(text=characters)
    subsetter.subset(font)
    font.flavor = 'woff2'
    font.save(str(font_path))
    after = font_path.stat().st_size

    return {'before': before, 'after': after, 'chars': len(characters)}


def _ensure_master(repo_root: Path, site_dir: Path, spec: FontSpec) -> Path | None:
    """Locate the master font.

    Returns the master Path, or None if it is missing, in which case the
    caller skips this spec and the font ships un-subsetted.

    There is deliberately no fallback that copies the deployed font back
    as the master: the masters are the shipped source files, and the
    deployed copy may already be a subset, so that would overwrite a full
    font in the repo with a cut-down one.
    """
    master_path = repo_root / spec.master_rel
    if master_path.exists():
        return master_path
    print(f"   ⚠️  {spec.label}: master not found at {spec.master_rel} — skipping")
    return None


def _cache_key(master_path: Path, characters: str) -> str:
    """Identity of a subset: the master font, and the glyphs kept from it.

    Keyed on the resolved character set, NOT on a hash of the HTML corpus.
    The corpus was the obvious choice and it never hit once: changelog and
    stats pages embed build metrics and so change on every single deploy, so
    a corpus hash is different every run even when no glyph is. Keying on the
    output of the scan instead means the subset is skipped whenever the
    characters are the same, however much the pages moved underneath.

    This does mean the scan still runs — hence collect_chars_for_specs
    parsing each page once for all fonts rather than once per font.
    """
    h = hashlib.blake2b(digest_size=16)
    h.update(master_path.read_bytes())
    h.update(b'\0')
    h.update(characters.encode('utf-8'))
    return h.hexdigest()


def _load_cache(site_dir: Path) -> dict:
    cache_path = site_dir / _CACHE_REL
    if cache_path.exists():
        try:
            return json.loads(cache_path.read_text(encoding='utf-8'))
        except (json.JSONDecodeError, OSError):
            pass
    return {}


def _save_cache(site_dir: Path, cache: dict) -> None:
    cache_path = site_dir / _CACHE_REL
    try:
        cache_path.parent.mkdir(parents=True, exist_ok=True)
        cache_path.write_text(json.dumps(cache, indent=2, sort_keys=True),
                              encoding='utf-8')
    except OSError as e:
        print(f"⚠️  Could not write font subset cache: {e}")


def _process_one(repo_root: Path, site_dir: Path, spec: FontSpec,
                 used: set, cache: dict) -> dict | None:
    """Restore master → target and subset it, unless the cache says the
    identical subset is already deployed.

    The step took ~43s of a 319s deploy (13.5%) rebuilding five files whose
    glyph sets essentially never change — Anton has been stable at 87 used
    characters. `used` is passed in because the scan is now shared across all
    specs (see collect_chars_for_specs).
    """
    master_path = _ensure_master(repo_root, site_dir, spec)
    if not master_path:
        return None

    font_path = site_dir / spec.target_rel
    font_path.parent.mkdir(parents=True, exist_ok=True)

    full_set = ''.join(sorted(used | set(spec.safety_pad)))

    key = _cache_key(master_path, full_set)
    cached = cache.get(spec.target_rel)
    if (cached and cached.get('key') == key and font_path.exists()
            and font_path.stat().st_size == cached.get('after')):
        return {'label': spec.label, 'file': font_path.name,
                'before': cached.get('before', 0), 'after': cached['after'],
                'chars': len(full_set), 'used_chars': len(used),
                'total_chars': len(full_set), 'cached': True}

    shutil.copy2(master_path, font_path)

    try:
        stats = _subset_font(font_path, full_set)
    except Exception as e:
        print(f"❌ {spec.label}: failed to subset {font_path.name}: {e}")
        return None

    cache[spec.target_rel] = {'key': key, 'before': stats['before'],
                              'after': stats['after'],
                              'used_chars': len(used),
                              'total_chars': len(full_set)}

    stats['label'] = spec.label
    stats['file'] = font_path.name
    stats['used_chars'] = len(used)
    stats['total_chars'] = len(full_set)
    return stats


def main():
    if not _DEPS_OK:
        print(f"⚠️  Font subsetting skipped — {_DEPS_ERROR}")
        print("   Install with: pip install 'fonttools[woff]'")
        sys.exit(0)

    site_dir = Path(sys.argv[1] if len(sys.argv) > 1 else 'public')
    repo_root = Path(__file__).resolve().parent.parent

    html_count = len(list(site_dir.rglob('*.html')))
    print(f"🔤 Subsetting {len(FONT_SPECS)} fonts against {html_count} HTML files in {site_dir}")

    cache = _load_cache(site_dir)
    # One parse per changed page for every spec; unchanged pages reuse the
    # characters stored last build.
    page_cache = _load_page_cache(site_dir, FONT_SPECS)
    scan = {}
    collected = collect_chars_for_specs(site_dir, FONT_SPECS, page_cache, scan)
    _save_page_cache(site_dir, page_cache)
    print(f"   🔎 Scanned {scan['scanned']} of {scan['pages']} pages "
          f"({scan['pages'] - scan['scanned']} unchanged since last build)")

    results = []
    for spec in FONT_SPECS:
        print(f"\n   • {spec.label} ({spec.target_rel})")
        stats = _process_one(repo_root, site_dir, spec,
                             collected[spec.target_rel], cache)
        if stats:
            saved = stats['before'] - stats['after']
            pct = saved / stats['before'] * 100 if stats['before'] else 0
            print(f"     used={stats['used_chars']} chars (+safety pad → {stats['total_chars']})")
            suffix = '  [cached — master + charset unchanged]' if stats.get('cached') else ''
            print(f"     {stats['before']:>7} → {stats['after']:>7} bytes "
                  f"({pct:.1f}% saved){suffix}")
            results.append(stats)

    _save_cache(site_dir, cache)

    if not results:
        print("\n⚠️  No fonts were subsetted.")
        return

    total_before = sum(r['before'] for r in results)
    total_after = sum(r['after'] for r in results)
    total_saved = total_before - total_after
    pct = total_saved / total_before * 100 if total_before else 0
    print(f"\n✅ Total: {total_before/1024:.1f} KB → {total_after/1024:.1f} KB "
          f"({total_saved/1024:.1f} KB saved, {pct:.1f}%)")


if __name__ == '__main__':
    main()
