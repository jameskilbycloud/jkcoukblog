# Scripts Directory

A guide to the scripts you run or debug directly. It is **not** a full
inventory: `scripts/` holds 70+ modules, many of them collaborators that
`wp_to_static_generator.py` and `html_transformer.py` import. The complete
list, one line per file, is the repository structure in the
[main README](../README.md#-repository-structure); the order they run in is in
[docs/DEPLOYMENT.md](../docs/DEPLOYMENT.md#build-and-deploy-workflow).

## Quick Reference: Which Script Should I Use?

| Task | Script | Status |
|------|--------|--------|
| Generate static site from WordPress | `wp_to_static_generator.py` | ✅ CI/CD |
| Validate WordPress before generation | `validate_wordpress_source.py` | ✅ CI/CD |
| Spell check with AI | `ollama_spell_checker.py` | ✅ CI/CD |
| Spell check with auto-fix | `wp_spell_check_and_fix.py` | 🔧 Manual |
| Optimize images (AVIF/WebP) | `optimize_images.py` | ✅ CI/CD |
| Test live site manually | `test_live_site_formatting.py` | 🔧 Manual |
| Manage build cache | `manage_build_cache.py` | 🔧 Manual |
| Purge Cloudflare cache | `purge_static_cache.sh` | ✅ CI/CD |

## Legend

- ✅ **CI/CD** - Automatically runs in GitHub Actions workflow
- 🔧 **Manual** - Run manually when needed
- 📦 **Library** - Imported by other scripts, not run directly
- 🌐 **Frontend** - Client-side JavaScript

---

## CI/CD Pipeline Scripts (24 scripts)

These scripts run automatically as part of the `.github/workflows/deploy-static-site.yml` workflow.

### Core Generation & Validation

#### `wp_to_static_generator.py` ✅
**Purpose:** Main WordPress to static site converter
**What it does:** Fetches content from WordPress REST API and generates a complete static website
**Usage:** `python3 scripts/wp_to_static_generator.py ./output-directory`
**Key features:**
- Incremental builds (only regenerates changed content)
- Supports posts, pages, categories, tags
- Generates responsive images, sitemaps, RSS feeds
- Injects analytics, comments, and performance optimizations

#### `validate_wordpress_source.py` ✅
**Purpose:** Pre-generation WordPress health check
**What it does:** Validates WordPress source health BEFORE static site generation to catch issues early
**Usage:** `python3 scripts/validate_wordpress_source.py`
**Validates:**
- WordPress API accessibility and authentication
- No broken media references (featured images, embedded images)
- Valid category and tag assignments
- SEO readiness (titles, meta descriptions, featured images)
- Exits with code 1 if critical errors found, blocking deployment

#### `incremental_builder.py` 📦
**Purpose:** Incremental build system (library module)
**What it does:** Tracks content changes and enables incremental builds
**Usage:** Imported by `wp_to_static_generator.py`
**How it works:**
- Uses `.build-cache.json` to track content hashes
- Only rebuilds posts/pages that changed since last build
- Saves significant time on large sites

---

### Content Processing

#### `markdown_exporter.py` ✅
**Purpose:** Export posts to markdown with frontmatter
**What it does:** Converts HTML posts to markdown format for version control and portability
**Usage:** `python3 scripts/markdown_exporter.py <source-dir> <markdown-url>`
**Output:** Creates markdown files in `public/markdown/` with YAML frontmatter

#### `markdown_api.py` ✅
**Purpose:** Generate JSON API from markdown files
**What it does:** Creates a JSON API for programmatic access to blog content
**Usage:** `python3 scripts/markdown_api.py <markdown-dir> <api-dir>`
**Output:** Creates JSON files in `public/api/` for each post

---

### Image Optimization

#### `optimize_images.py` ✅
**Purpose:** Convert images to modern formats (AVIF/WebP)
**What it does:** Generates AVIF and WebP variants of all images using parallel processing
**Usage:** `python3 scripts/optimize_images.py`
**Key features:**
- Parallel processing for speed
- Caching to avoid re-processing
- Creates variants for responsive images
- Significant file size reduction

#### `convert_images_to_picture.py` ✅
**Purpose:** Convert img tags to picture elements
**What it does:** Replaces simple `<img>` tags with `<picture>` elements for modern image formats
**Usage:** `python3 scripts/convert_images_to_picture.py`
**Benefits:**
- Serves AVIF to supported browsers
- Falls back to WebP, then original format
- Improves page load performance

---

### CSS & HTML Optimization

#### `extract_critical_css.py` ✅
**Purpose:** Extract and inline above-the-fold CSS
**What it does:** Identifies critical CSS for above-the-fold content and inlines it
**Usage:** `python3 scripts/extract_critical_css.py`
**Benefits:**
- Improves First Contentful Paint (FCP)
- Reduces render-blocking CSS
- Better Core Web Vitals scores

#### `optimize_css.py` ✅
**Purpose:** Remove unused CSS + minification
**What it does:** Two modes - remove unused CSS selectors and minify
**Usage:**
- `python3 scripts/optimize_css.py --remove-unused` (remove unused CSS)
- `python3 scripts/optimize_css.py --minify` (minify CSS)

#### `minify_html.py` ✅
**Purpose:** HTML minification
**What it does:** Removes whitespace, comments, and unnecessary characters from HTML
**Usage:** `python3 scripts/minify_html.py`
**Benefits:** Reduces HTML file size by 10-30%

#### `enhance_html_performance.py` ✅
**Purpose:** Add lazy loading, async/defer, preconnect
**What it does:** Adds performance optimizations to HTML
**Enhancements:**
- Lazy loading for images below the fold
- `async`/`defer` for non-critical JavaScript
- DNS prefetch and preconnect for external resources

#### `fix_seo_issues.py` ✅
**Purpose:** Fix common SEO problems
**What it does:** Automatically fixes SEO issues in HTML
**Fixes:**
- Missing or duplicate title tags
- Missing or short meta descriptions
- Missing canonical URLs
- Multiple H1 tags
- Missing image alt attributes

---

### Validation

#### `validate_html.py` ✅
**Purpose:** Final HTML validation post-optimization
**What it does:** Validates HTML structure and links after all optimizations
**Usage:** `python3 scripts/validate_html.py`
**Checks:**
- Broken internal links
- Missing image assets
- Missing alt attributes
- HTML structure validity

#### `validate_deployment.py` ✅
**Purpose:** Comprehensive post-optimization validation
**What it does:** Validates all build artifacts before deployment
**Usage:** `python3 scripts/validate_deployment.py <site-directory>`
**Validates:**
- `_redirects` under the Cloudflare Pages 100-rule limit
- Image format variants (AVIF/WebP)
- Picture element structure
- Minification success
- Critical CSS injection
- Utterances comment integration
- Plausible Analytics integration

#### `content_validator.py` ✅
**Purpose:** Content quality validation (non-blocking)
**What it does:** Checks content quality without blocking deployment
**Usage:** `python3 scripts/content_validator.py`
**Checks:**
- Broken links
- Missing alt text
- SEO basics (titles, descriptions)
- Performance issues
- Accessibility concerns

---

### Security & Analytics Testing

#### `test_csp.py` ✅
**Purpose:** Consolidated CSP validation for all third-party services
**What it does:** Tests that Content Security Policy headers allow Utterances, Credly, and Plausible
**Usage:**
- `python3 scripts/test_csp.py` — Test all providers
- `python3 scripts/test_csp.py utterances` — Test one provider
- `python3 scripts/test_csp.py credly plausible` — Test specific providers
**Validates:** script-src, frame-src, and connect-src for each provider's required domains

---

### Quality Assurance

#### `ollama_spell_checker.py` ✅
**Purpose:** Two-stage spell checking (pyspellchecker + AI)
**What it does:** Sophisticated spell checking using AI (Ollama)
**Usage:** `python3 scripts/ollama_spell_checker.py`
**How it works:**
1. First pass: pyspellchecker for common misspellings
2. Second pass: Ollama AI for context-aware corrections
3. Generates spell check report (non-blocking)

---

### URL & Metadata

#### `finalize_output.py` ✅
**Purpose:** The last write to the build before publishing (`make finalize`)
**What it does:** Writes the IndexNow key file and `security.txt`, then rewrites absolute `https://jameskilby.co.uk/` URLs to root-relative ones (`convert_to_staging.py`), keeping canonical, Open Graph and JSON-LD URLs absolute
**Usage:** `python3 scripts/finalize_output.py ./static-output`

#### `generate_changelog.py` ✅
**Purpose:** Generate the `/changelog/` page (`make pages`)
**What it does:** Deployment statistics, recent commits and Lighthouse history. The history is read from the previously published site (`--previous`), so a full rebuild doesn't reset it
**Usage:** `python3 scripts/generate_changelog.py ./static-output --previous ./public`

#### `generate_stats_page.py` ✅
**Purpose:** Generate the `/stats/` page with the Plausible embed (`make pages`)
**Usage:** `PLAUSIBLE_SHARE_LINK=<token> python3 scripts/generate_stats_page.py ./static-output`

---

### SEO & Search

#### `submit_indexnow.py` ✅
**Purpose:** Submit pages to IndexNow (Bing/Yandex)
**What it does:** The deploy passes `--only` with the HTML files that changed in the published commit; without it every indexable page is submitted. Noindex pages and the 404 body are never submitted
**Usage:** `python3 scripts/submit_indexnow.py public [--only changed-html.txt]`

#### `upload_search_index.py` ✅
**Purpose:** Upload `search-index.json` to the `SEARCH_INDEX` KV namespace (post-deploy)
**Usage:** `CLOUDFLARE_API_TOKEN=… CLOUDFLARE_ACCOUNT_ID=… KV_SEARCH_INDEX_ID=… python3 scripts/upload_search_index.py public/search-index.json`

---

### Cache Management

#### `purge_static_cache.sh` ✅
**Purpose:** Purge Cloudflare cache for static assets
**What it does:** Clears Cloudflare cache after deployment
**Usage:** `bash scripts/purge_static_cache.sh`
**Environment variables required:**
- `CLOUDFLARE_ZONE_ID`
- `CLOUDFLARE_API_TOKEN`

---

## Development & Utility Scripts (3 scripts)

These scripts are for manual use during development or debugging.

### Manual Testing

#### `test_live_site_formatting.py` 🔧
**Purpose:** Comprehensive live site testing
**What it does:** Tests the deployed live site for various issues
**Usage:** `python3 scripts/test_live_site_formatting.py`
**Tests:**
- HTML structure and validity
- CSS loading and formatting
- JavaScript functionality
- SEO metadata presence
- Analytics tracking (Plausible)
- Comment system (Utterances)
- Responsive images
- Performance headers

**When to use:** Manual verification after deployment or when debugging issues on the live site

---

### Alternative Tools

#### `wp_spell_check_and_fix.py` 🔧
**Purpose:** Spell checker with auto-fix capability
**What it does:** Alternative spell checker that can automatically correct misspellings in WordPress
**Usage:** `python3 scripts/wp_spell_check_and_fix.py`
**Key difference from ollama_spell_checker.py:**
- **Auto-fix:** Writes corrections back to WordPress
- **Simpler:** Uses only pyspellchecker (no AI)
- **Manual:** Not in automated workflow

**When to use:** When you want to quickly auto-correct common misspellings in WordPress posts

**Note:** For automated spell checking in CI/CD, use `ollama_spell_checker.py` instead.

---

### Cache Management

#### `manage_build_cache.py` 🔧
**Purpose:** Manage incremental builder cache
**What it does:** View, clear, or get stats about the incremental build cache
**Usage:**
- `python3 scripts/manage_build_cache.py view` - View cache contents
- `python3 scripts/manage_build_cache.py clear` - Clear cache
- `python3 scripts/manage_build_cache.py stats` - Show cache statistics

**When to use:**
- Debugging incremental build issues
- Forcing a full rebuild
- Understanding what's cached

---

## Support & Configuration (3 scripts)

### Configuration

#### `config.py` 📦
**Purpose:** Centralized configuration for all scripts
**What it does:** Defines WordPress URL, target domain, and other settings
**Usage:** Imported by other scripts
**Key settings:**
- `WP_URL` - WordPress source URL
- `TARGET_DOMAIN` - Target static site domain
- `PLAUSIBLE_URL` - Plausible Analytics instance URL

---

### Triggers

#### `streamdeck-deploy.sh` 🔧
**Purpose:** Stream Deck integration for manual workflow trigger
**What it does:** Triggers GitHub Actions workflow via Stream Deck button
**Usage:** Configure as a Stream Deck "Open" action; see [docs/STREAMDECK.md](../docs/STREAMDECK.md)
**Requires:**
- GitHub CLI (`gh`), authenticated
- Stream Deck software

---

## Frontend (1 file)

#### `search.js` 🌐
**Purpose:** Client-side search UI using Fuse.js
**What it does:** Powers the `/search/` page with fuzzy search functionality
**Technology:** Fuse.js (client-side fuzzy search library)
**Usage:** Loaded automatically on search page

---

## Workflow Integration

The order the ✅ CI/CD scripts run in, and which steps are blocking, is in
[docs/DEPLOYMENT.md](../docs/DEPLOYMENT.md#build-and-deploy-workflow). In short:
CSP and WordPress pre-flight checks → generate → Markdown/`llms.txt` →
images → internal links → CSS → single-pass HTML transform
(`html_transformer.py`, which runs the SEO, `<picture>`, performance,
critical-CSS and minify passes) → standalone/changelog/stats pages → OG images
→ path manifest + Worker → fonts → JS → validation → finalize
(`finalize_output.py`) → publish to the `site` branch → KV/CDN purge and
IndexNow. Each step is a Makefile target; `make help` lists them.

## Common Tasks

### "I want to test changes without deploying"
1. Run `wp_to_static_generator.py` locally
2. Run `test_live_site_formatting.py` (after deploying to staging)

### "I want to force a full rebuild"
1. Run `manage_build_cache.py clear`
2. Trigger workflow

### "I want to check WordPress health"
```bash
export WP_AUTH_TOKEN="your_token"
python3 scripts/validate_wordpress_source.py
```

### "I want to test CSP for third-party services"
```bash
python3 scripts/test_csp.py                # All providers
python3 scripts/test_csp.py plausible      # Plausible only
```

### "I want to auto-fix spelling mistakes"
```bash
python3 scripts/wp_spell_check_and_fix.py
```

---

## Maintainers

For questions or issues with these scripts, refer to:
- GitHub repository: https://github.com/jameskilbycloud/jkcoukblog
- Workflow file: `.github/workflows/deploy-static-site.yml`

Last updated: 2026-11-12
