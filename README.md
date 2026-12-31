# WordPress to Static Site Automation

🚀 **Automated WordPress to Static Site Generator** with AI spell-checking, SEO optimisations, AVIF/WebP image conversion, and Cloudflare Pages deployment via GitHub Actions.

📚 **[Complete Documentation Hub →](docs/README.md)**

## 🎯 Overview

This repository contains a complete automation pipeline that:

- ✅ **Connects to WordPress CMS** via REST API (supports Cloudflare Access protected sites)
- ✅ **Generates a static site** with all content, assets, and metadata — **incrementally** (only posts modified since last build are re-fetched)
- ✅ **Applies AI spell-checking** via Ollama (non-blocking, incremental)
- ✅ **Optimises images** to AVIF/WebP with `<picture>` elements and intelligent caching
- ✅ **Transforms HTML in a single pass** — SEO fixes, `<picture>` conversion, performance hints, critical CSS inlining, and minification in one parse cycle per file
- ✅ **Generates extras** — per-post Open Graph images, `llms.txt`, Markdown export + JSON API, subsetted self-hosted fonts
- ✅ **Validates content** — SEO, accessibility, JSON-LD, og:image, security headers, plus Playwright UI smoke tests
- ✅ **Deploys to Cloudflare Pages** from a dedicated `site` branch, with a selective KV HTML cache purge after deploy
- ✅ **Submits changed pages to IndexNow** after each deploy so crawlers see fresh content immediately

## 🏗️ Architecture

```
WordPress CMS (Private)  →  Static Site Generator  →  `site` branch        →  Cloudflare Pages (Public)
wordpress.jameskilby.cloud  |                         (one commit, public/)    jameskilby.co.uk
(Behind Cloudflare Access)  |                         |                        (Public Static Site)
                             |                         |
                        Self-Hosted Runner        Auto-Deploy (production branch = site)
                        (has CF Access token)     + Advanced Mode Worker (_worker.js)
                                                  + KV HTML Cache
```

`main` holds code only; `public/` is gitignored. Each deploy force-pushes the built site as a single commit to `site` — see [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md#the-site-branch).

## 📁 Repository Structure

```
├── .github/
│   ├── workflows/
│   │   ├── deploy-static-site.yml         # Main build + deploy pipeline
│   │   ├── force-full-deploy.yml          # Full (non-incremental) rebuild trigger
│   │   ├── python-checks.yml              # pytest, ruff, ShellCheck, Worker tests on code changes
│   │   ├── quality-checks.yml             # Lighthouse + live site formatting tests (post-deploy + daily)
│   │   ├── link-check.yml                 # Weekly broken-link check of the published site → issue
│   │   ├── wordpress-backup.yml           # WordPress DB + content backup to S3 on TrueNAS (1st + 15th)
│   │   ├── secret-scan.yml                # Gitleaks secret scanning (weekly)
│   │   ├── rollback-site.yml              # Roll back via Cloudflare Pages deployments
│   │   └── issue-to-slack-improved.yml    # GitHub issue → Slack notifications
│   └── CODEOWNERS                         # Auto-assign PR reviewers
├── scripts/                               # Python & shell automation
│   ├── ci/                                # Long workflow step bodies: deploy (generate, images,
│   │                                      #   publish to site, wait for Pages, KV purge) and
│   │                                      #   backup (DB dump over SSH, S3 upload)
│   ├── wp_to_static_generator.py          # Core WordPress → static converter (orchestrator;
│   │                                      #   wires the collaborators below, one per page/build)
│   │   ├── site_artifacts_builder.py      #   sitemap/RSS/robots.txt, search index, script injection
│   │   ├── content_schema_rewriter.py     #   URL rewriting + schema.org JSON-LD
│   │   ├── header_footer_chrome.py        #   logo, search box, social icons, footer credit
│   │   ├── wordpress_cleanup.py           #   WP artifact stripping + embed→iframe conversion
│   │   ├── image_loading_optimizer.py     #   lazy-loading strategy, responsive sizes
│   │   ├── page_seo_meta.py               #   taxonomy meta, pagination dedup, thin-page noindex
│   │   ├── content_card_fixups.py         #   footer links, byline dates, category trimming
│   │   ├── content_enrichment_ux.py       #   copy-code button, reading-time indicator
│   │   ├── breadcrumb_navigation.py       #   breadcrumb trail + BreadcrumbList schema
│   │   ├── social_links.py                #   "Connect with me" footer links
│   │   ├── homepage_redesign.py           #   stats ribbon + homepage hero/layout
│   │   ├── wp_content_discovery.py        #   WP REST content-URL + media-asset discovery
│   │   ├── asset_pipeline.py              #   asset extraction + concurrent download
│   │   ├── related_posts.py               #   post index + scored related-posts injection
│   │   ├── inline_css_fixups.py           #   inline-CSS extraction, ?ver= stripping, Splide carousel
│   │   └── head_chrome_optimizations.py   #   comments, favicons, brutalist CSS, analytics
│   ├── wp_session.py                      # Shared WP REST session factory (auth + retry/backoff)
│   ├── parsed_html.py                     # Parse each HTML file once per process (shared by validators)
│   ├── backup_wordpress_content.py        # REST export for the WordPress backup (posts, pages, media)
│   ├── incremental_builder.py             # BLAKE2b incremental build cache
│   ├── config.py                          # Centralised configuration
│   ├── prune_unreferenced_media.py        # Deletes uploads no page references (draft-only images, unused sizes)
│   ├── prune_unreferenced_assets.py       # Deletes assets/ stylesheets no page links (last optimise step)
│   ├── purge_deleted_files.py             # Purges files a deploy removed from the Cloudflare cache
│   ├── optimize_images.py                 # AVIF/WebP generation (parallel, cached)
│   ├── optimize_css.py                    # CSS unused-selector removal + minification
│   ├── derive_dynamic_classes.py          # Derives the JS-applied class allowlist for optimize_css.py
│   ├── html_transformer.py                # Single-pass HTML transformer (SEO, <picture>,
│   │                                      #   perf hints, critical CSS, minify)
│   ├── convert_images_to_picture.py       # <picture> conversion (used by transformer)
│   ├── extract_critical_css.py            # Critical CSS extraction (used by transformer)
│   ├── enhance_html_performance.py        # Performance hints (used by transformer)
│   ├── fix_seo_issues.py                  # SEO auto-fixer (used by transformer)
│   ├── minify_html.py                     # HTML minification (used by transformer)
│   ├── minify_js.py                       # JavaScript minification
│   ├── internal_links.py                  # Contextual internal links for orphan posts
│   ├── generate_og_images.py              # Per-post Open Graph image generation
│   ├── generate_favicon.py                # Favicons generated from the locked JK logo
│   ├── generate_llms_txt.py               # llms.txt generation for AI crawlers
│   ├── generate_soft404_artefacts.py      # Soft-404 detection artefacts
│   ├── copy_standalone_pages.py           # Copies self-contained tools (e.g. /vmc-analyzer/) into the build
│   ├── site_layout.py                     # Which built pages are not WordPress pages (tools, changelog, stats, 404)
│   ├── stamp_worker_manifest.py           # Stamps Advanced Mode Worker manifest
│   ├── subset_fonts.py                    # Subsets the six self-hosted fonts to used characters
│   ├── content_validator.py               # SEO, JSON-LD, accessibility, security
│   ├── validate_html.py                   # HTML structural validation
│   ├── validate_deployment.py             # Post-optimisation deployment checks
│   ├── validate_seo.py                    # SEO validation
│   ├── validate_wordpress_source.py       # Pre-build WordPress health check
│   ├── drift_baseline.py                  # SEO drift check — catches silent regressions on
│   │                                      #   unattended auto-deploys
│   ├── fetch_gsc.py                       # Google Search Console indexing/coverage data
│   ├── test_csp.py                        # CSP validation (Utterances, Plausible)
│   ├── test_interactive_ui.py             # Playwright interactive UI smoke tests
│   ├── test_live_site_formatting.py       # Live site formatting + performance tests
│   ├── markdown_exporter.py               # Exports content as Markdown
│   ├── markdown_api.py                    # Generates /api/ JSON endpoints
│   ├── submit_indexnow.py                 # Submits changed URLs to IndexNow
│   ├── generate_changelog.py              # Generates changelog page
│   ├── generate_stats_page.py             # Generates Plausible stats embed page
│   ├── generate_build_report.py           # Build metrics reporting
│   ├── build_stats.py                     # Shared Lighthouse/git stats helpers (changelog + stats page)
│   ├── finalize_output.py                 # Last build step: IndexNow key, security.txt, relative URLs, CSP hashes
│   ├── convert_to_staging.py              # Absolute → root-relative URLs (used by finalize_output.py)
│   ├── ollama_spell_checker.py            # AI spell checker (Ollama/Llama)
│   ├── cf_kv_client.py                    # Shared Cloudflare Workers KV helpers
│   ├── upload_search_index.py             # Search index → Workers KV (post-deploy)
│   ├── purge_html_kv_cache.py             # Bulk-delete html:* entries from KV
│   ├── purge_soft404_kv_cache.py          # Ad-hoc soft-404 KV purge
│   ├── restore_seeded_urls.py             # Seeded HTML back to absolute URLs before validation
│   ├── fix_duplicate_resource_hints.py    # Deduplicate preconnect/prefetch hints
│   ├── purge_static_cache.sh              # Cloudflare edge cache purge
│   └── streamdeck-deploy.sh               # Stream Deck deployment trigger
├── _worker.template.js                    # Cloudflare Pages Advanced Mode Worker
│                                          #   → copied to public/_worker.js at deploy
│                                          #   KV cache, smart TTL, view tracking,
│                                          #   security headers, /markdown/ + /api/ routing
├── docs/                                  # Documentation hub
│   ├── README.md                          # Documentation index
│   ├── TODO.md                            # Open-work list
│   ├── DEPLOYMENT.md                      # Deployment guide
│   ├── OPTIMIZATION.md                    # Performance optimisation reference
│   ├── FEATURES.md                        # Feature documentation
│   ├── SEO.md                             # SEO implementation details
│   ├── IMAGE_OPTIMIZATION.md              # Image optimisation guide
│   ├── DEVELOPMENT.md                     # Local development guide
│   ├── TESTING.md                         # Testing procedures
│   ├── CHANGELOG.md                       # /changelog/ page generator
│   ├── PAGES_KV_SETUP.md                  # Cloudflare KV setup
│   ├── STREAMDECK.md                      # Stream Deck deploy button
│   ├── homelab-power-widget.md            # Live homelab power-draw widget on /lab/
│   └── seo/                               # Dated SEO audits + monthly/ reports
├── public/                                # Build output — gitignored; published to the `site` branch
├── workers/                               # Cloudflare Workers (deployed independently)
│   └── search-api.js                      # Search API endpoint
├── Makefile                               # Build pipeline targets (make help)
├── CONTRIBUTING.md                        # Contribution guidelines
├── wrangler.toml                          # Cloudflare Wrangler configuration
├── _headers                               # Cloudflare Pages HTTP header rules
└── README.md                              # This file
```

## 🚀 Quick Start

### GitHub Actions (Recommended)

1. **Set up a self-hosted GitHub runner** (required for Cloudflare Access):
   ```bash
   # Settings → Actions → Runners → New self-hosted runner
   ```
   Deploys prefer the Mac mini runner and fall back to the Linux one; backups
   and rollbacks always use Linux. Mac setup and the `RUNNER_STATUS_TOKEN`
   secret: [docs/DEPLOYMENT.md → Runners](docs/DEPLOYMENT.md#runners).

2. **Add repository secrets:**
   - `WP_AUTH_TOKEN` — WordPress Basic Auth token (required)
   - `SLACK_WEBHOOK_URL` — Slack notifications (optional)
   - `OLLAMA_API_CREDENTIALS` — AI spell check (optional)
   - `CACHE_PURGE_TOKEN` — KV cache purge (optional)
   - `CLOUDFLARE_API_TOKEN` — Cloudflare API (optional, for cache purge + KV)
   - `CLOUDFLARE_ACCOUNT_ID` — Account ID for KV operations (optional)
   - `CLOUDFLARE_ZONE_ID` — Zone ID for static asset purge (optional)
   - `KV_SEARCH_INDEX_ID` — KV namespace for search index (optional)
   - `PLAUSIBLE_SHARE_LINK` — Plausible stats page (optional)

3. **Trigger a build:**
   ```bash
   gh workflow run deploy-static-site.yml
   ```

### Manual Generation

```bash
export WP_AUTH_TOKEN="your_wordpress_auth_token_here"

# Using Make
make build          # Full pipeline: validate-source → generate → optimize → validate → finalize
make generate       # Generate only
make help           # Show all targets

# Or directly
python3 scripts/wp_to_static_generator.py ./static-output
```

`make build` works in `./static-output` throughout. To look at what's live, `make fetch-site` extracts the `site` branch into `./public`.

## 🔄 Build Pipeline

Every build step is a Makefile target, and `deploy-static-site.yml` runs them in
the same order as `make build`:

| Stage | What happens |
|-------|--------------|
| 0. Restore | Previous site from the `site` branch, incremental build cache, raw pre-transform HTML snapshot |
| 1. Pre-flight | CSP check · WordPress source health |
| 2. Generate | WordPress → `./static-output` (incremental; only referenced uploads) · Markdown export, `/api/`, `llms.txt` · prune unreferenced uploads |
| 3. Optimise | Images → internal links → CSS → single-pass HTML transform → standalone/changelog/stats pages → OG images → path manifest + Worker → font subset → JS minify → prune unreferenced stylesheets |
| 4. Validate | Playwright UI smoke tests · HTML, deployment, SEO and content-leak checks · SEO drift |
| 5. Finalize | IndexNow key, `security.txt`, relative URLs — the last write |
| 6. Publish | Build caches → `main`; `public/` → `site` (Cloudflare Pages deploys it) |
| 7. Post-deploy | Wait for Pages · search index → KV · KV and edge cache purge (incl. deleted files) · IndexNow (changed pages) · Lighthouse · Slack |

A separate, non-blocking job spell-checks recently changed posts afterwards.
The step-by-step table, with what blocks a deploy and what doesn't, is in
[docs/DEPLOYMENT.md](docs/DEPLOYMENT.md#build-and-deploy-workflow).

## ✨ Features

### 🖼️ Image Optimisation
- AVIF + WebP generation with `<picture>` elements for browser-native selection
- BLAKE2b-based caching — skips unchanged images across runs
- 4 parallel workers for fast processing (a full re-encode uses every runner core)
- `fetchpriority="high"` on the first `<main>`/`<article>` image (LCP candidate)
- `loading="lazy"` + `decoding="async"` on all other images
- Per-post Open Graph images generated at build time

### ⚡ Performance
- Single-pass HTML transformer — one BeautifulSoup parse/serialise cycle per file instead of 5–6 separate passes
- Critical CSS extracted and inlined for zero render-blocking on first paint
- All six self-hosted font files subsetted to only the characters actually used
- Plausible served same-origin through the Worker, so no third-party connection on the critical path
- Cloudflare KV HTML cache with smart TTL (5 min homepage, 15 min recent posts, 1 hr older)
- KV TTL uses absolute expiry — view-count updates do not reset the cache clock

### 🔍 SEO & Content Quality
- `og:image` validation — checks presence and absolute HTTPS URL
- JSON-LD structured data validation — checks presence, valid JSON, required Article fields
- Meta description expansion scoped to `<article>`/`<main>` (not nav or footer)
- Canonical URL warnings
- H1 deduplication
- `llms.txt` for AI crawlers
- IndexNow submission after deployment (Google discovers the sitemap via robots.txt + Search Console)

### 🔒 Security
- Content Security Policy in the repo-root `_headers` (stamped into the Worker at build time); `test_csp.py` fails the build if it would block Utterances or Plausible
- Inline script detection in content validator
- Mixed content detection
- Gitleaks secret scanning (pre-commit hook + weekly workflow)

### 📊 Analytics & Monitoring
- **Plausible Analytics** auto-injected on every page
- **Utterances** comments (GitHub Issues backed, dark theme)
- **Slack notifications** on success and failure
- **GitHub Actions summary** with per-step metrics
- **Playwright UI smoke tests** before every deploy (a failed UI test blocks the deploy; a browser setup problem is reported but doesn't block)

## ⚙️ Configuration

All URLs and domains are centralised in `scripts/config.py`:
- `WP_URL`: `https://wordpress.jameskilby.cloud`
- `TARGET_DOMAIN`: `https://jameskilby.co.uk`
- `STAGING_DOMAIN`: `jkcoukblog.pages.dev`
- `OLLAMA_URL`: `https://ollama.jameskilby.cloud`
- `PLAUSIBLE_URL`: `plausible.jameskilby.cloud`

Secrets (tokens, credentials) remain in environment variables and GitHub Secrets.

## 📋 Prerequisites

- Python 3.11+
- `pip install -r requirements.txt`
- System tools: `jq`, `bc` (used by the workflow's shell steps)
- Self-hosted GitHub runner (for Cloudflare Access authentication)
- `WP_AUTH_TOKEN` environment variable

## 🤖 GitHub Actions Workflows

### Workflow Status Badges

[![Deploy Static Site](https://github.com/jameskilbycloud/jkcoukblog/actions/workflows/deploy-static-site.yml/badge.svg)](https://github.com/jameskilbycloud/jkcoukblog/actions/workflows/deploy-static-site.yml)
[![Python Checks](https://github.com/jameskilbycloud/jkcoukblog/actions/workflows/python-checks.yml/badge.svg)](https://github.com/jameskilbycloud/jkcoukblog/actions/workflows/python-checks.yml)
[![Quality Checks](https://github.com/jameskilbycloud/jkcoukblog/actions/workflows/quality-checks.yml/badge.svg)](https://github.com/jameskilbycloud/jkcoukblog/actions/workflows/quality-checks.yml)
[![Secret Scan](https://github.com/jameskilbycloud/jkcoukblog/actions/workflows/secret-scan.yml/badge.svg)](https://github.com/jameskilbycloud/jkcoukblog/actions/workflows/secret-scan.yml)

| Workflow | Purpose |
|----------|---------|
| `deploy-static-site.yml` | Main build + deploy pipeline (spell check runs as a non-blocking job within it) |
| `force-full-deploy.yml` | Full (non-incremental) rebuild — manual, and weekly on Sundays 03:00 UTC |
| `python-checks.yml` | `pytest` + `ruff` on every change under `scripts/`/`tests/` |
| `quality-checks.yml` | Lighthouse audits + live site formatting tests (after every deploy, plus daily at 03:00 UTC) |
| `link-check.yml` | Broken links and missing files in the published site (lychee) → one `broken-links` issue, closed when clean — Mondays 06:43 UTC |
| `wordpress-backup.yml` | WordPress database + content backup to S3 on TrueNAS (1st + 15th of month). What it saves, its configuration and how to restore: [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md#wordpress-backups) |
| `secret-scan.yml` | Gitleaks secret scanning (on push/PR to main, plus weekly full-history scan) |
| `rollback-site.yml` | Roll back to an earlier Cloudflare Pages deployment |
| `issue-to-slack-improved.yml` | GitHub issue → Slack notifications |

### Useful Commands

```bash
# Trigger a build
gh workflow run deploy-static-site.yml

# List recent runs
gh run list --limit 10

# Watch a live run
gh run watch

# View logs for a specific run
gh run view <run-id> --log

# Re-run only failed jobs
gh run rerun <run-id> --failed
```

## 📚 Documentation

| File | Contents |
|------|----------|
| [docs/README.md](docs/README.md) | Documentation hub |
| [docs/TODO.md](docs/TODO.md) | Open-work list |
| [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md) | Deploy workflow, `site` branch, Worker, rollback, secrets, troubleshooting |
| [docs/OPTIMIZATION.md](docs/OPTIMIZATION.md) | Compression, image, CSS, and JS optimisations |
| [docs/FEATURES.md](docs/FEATURES.md) | Analytics, search, RSS, comments |
| [docs/SEO.md](docs/SEO.md) | SEO implementation details |
| [docs/IMAGE_OPTIMIZATION.md](docs/IMAGE_OPTIMIZATION.md) | Image optimisation deep-dive |
| [docs/DEVELOPMENT.md](docs/DEVELOPMENT.md) | Local development guide |
| [docs/TESTING.md](docs/TESTING.md) | Testing procedures and live site checks |
| [docs/CHANGELOG.md](docs/CHANGELOG.md) | How the public `/changelog/` page is generated |
| [docs/PAGES_KV_SETUP.md](docs/PAGES_KV_SETUP.md) | Cloudflare KV setup |
| [docs/STREAMDECK.md](docs/STREAMDECK.md) | Stream Deck deploy button |
| [docs/homelab-power-widget.md](docs/homelab-power-widget.md) | Live homelab power-draw widget on `/lab/` |
| [docs/seo/](docs/seo/) | Dated SEO audits and monthly reports |

---

**Automating WordPress → Static since 2025** 🎉
