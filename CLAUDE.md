# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What this repo is

A WordPress → static site automation pipeline. WordPress (private, behind Cloudflare Access at `wordpress.jameskilby.cloud`) is the **source of truth** for content. Python scripts pull posts via the REST API, transform them, optimise everything, and publish the resulting static site (`public/`) to the `site` branch. Cloudflare Pages auto-deploys from `site`.

The site at `jameskilby.co.uk` is fronted by an Advanced Mode Worker (`_worker.template.js` → copied to `public/_worker.js` at deploy) that adds a KV-backed HTML cache, view tracking, smart TTLs, and security headers.

## Branch model — important

`main` holds code only. **The built site lives on the `site` branch**: a single parentless commit containing `public/`, force-pushed by `deploy-static-site.yml` on every deploy. Cloudflare Pages' production branch is `site`. `public/` is gitignored on main — the pipeline extracts the published site from `site` at the start of each build (incremental seeding, AVIF/WebP reuse) and diffs against it to decide what to purge.

Implications:
- `site` has no history by design. Don't branch from it, merge it, or open PRs against it. To undo a bad deploy use `rollback-site.yml`, which rolls back via Cloudflare Pages' own deployment history.
- The pipeline still commits small build caches to main (`chore(build): update build caches - <date>`), and `quality-checks.yml` commits Lighthouse scores (`chore(lighthouse): …`). Those are expected.
- Never hand-edit files inside `public/` to "fix" content — content changes belong in WordPress, not in the build artifact. Script/template changes are the only thing humans edit.
- Code changes (scripts, workflows, worker template) should go through a feature branch + PR.

## Common commands

The `Makefile` is the primary entry point and the single definition of the pipeline: `deploy-static-site.yml` calls its targets step by step, so `make build` runs the same commands in the same order as a deploy. Run `make help` to see all targets. Key ones:

```bash
make install         # pip install -r requirements.txt
make install-dev     # also installs requirements-dev.txt

make build           # full pipeline: validate-source → generate → optimize → validate → finalize
make generate        # WP REST → static, then markdown/API/llms.txt (writes to ./static-output by default)
make optimize        # images → internal links → CSS → HTML → pages → OG → manifest/Worker → fonts → JS → prune CSS
make validate        # test-csp + validate-html/-deployment/-seo/-leaks
make finalize        # IndexNow key, security.txt, relative URLs — the last write before publishing
make deploy-local    # serve ./static-output on :8080
make fetch-site      # extract the live build (site branch) into ./public

make test-csp        # CSP must allow Utterances and Plausible — fails build if not
make spell-check     # AI spell check of the last 3 posts (SPELL_POSTS=n; needs WP_AUTH_TOKEN + OLLAMA_API_CREDENTIALS)
```

`STATIC_DIR` defaults to `./static-output` and `OUTPUT_DIR` defaults to `STATIC_DIR`, so `make build` generates, optimises and validates the same directory. `PREVIOUS_DIR` (default `./public`) is the previously published site, read for the sitemap-shrink check and the Lighthouse history when it exists. `public/` is gitignored — CI only moves `static-output` there at publish time. To work against the live build instead: `make fetch-site`, then pass `OUTPUT_DIR=./public`.

`WP_AUTH_TOKEN` is **required** for any target that hits WordPress (`generate`, `validate-source`). Without it, generation will fail. The protected WP instance also requires running on a self-hosted runner with a Cloudflare Access service token — running `make generate` from a generic machine without that token will not work.

### Tests

Two layers:

1. **Unit tests** in `tests/` run with pytest (`make test` runs them plus the Worker's `node --test` suite). They cover the pure logic (incremental cache, critical-CSS truncation, the `wp_session` factory, config invariants) and pin the pipeline order: `tests/test_pipeline_order.py` checks that the Makefile and the deploy workflow run the build steps in dependency order. Linting is `make lint` (ruff, config in `ruff.toml` — critical rules only, tighten as files get touched — plus ShellCheck on `scripts/**.sh`). All of it runs in CI via `.github/workflows/python-checks.yml` on changes to `scripts/`, `tests/`, the Makefile or the deploy workflows.
2. **Pipeline test scripts** in `scripts/test_*.py` are single-purpose, run individually, and exit non-zero on failure:

```bash
python3 scripts/test_csp.py                                              # CSP validation
python3 scripts/test_live_site_formatting.py --url https://jkcoukblog.pages.dev   # live-site checks
```

### GitHub Actions

```bash
gh workflow run deploy-static-site.yml   # trigger main pipeline
gh run list --limit 10
gh run watch
gh run view <run-id> --log
gh run rerun <run-id> --failed
```

## Architecture

### The pipeline (see `.github/workflows/deploy-static-site.yml`; stage-by-stage table in `docs/DEPLOYMENT.md`)

The order matters and each stage assumes the previous one ran. The Makefile's `optimize` target documents why each optimisation step sits where it does, and `tests/test_pipeline_order.py` fails if the order breaks. If you modify a step, understand what consumes its output:

0. **Restore** — `public/` is extracted from the `site` branch (`PREV_SITE_SHA`); the incremental build cache and raw pre-transform HTML snapshot come from the Actions cache.
1. **Pre-flight** — CSP validation (`test_csp.py`) **fails the build** if the CSP would block Utterances or Plausible. The CSP lives in the repo-root `_headers` file (the build stamps the same line into `_worker.js` for Worker-built responses) — run `make test-csp` before changing it. Inline scripts are allowed by hash, not by `'unsafe-inline'`: see Finalize. Then WordPress source health (`validate_wordpress_source.py`), which also fails the build if any published post or page is authored by an account in `Config.FORBIDDEN_AUTHOR_SLUGS` (`claude`, the account Claude Code edits WordPress through) or if it can't check.
2. **Generate** (`scripts/ci/generate_site.sh` → `wp_to_static_generator.py` → `./static-output`) — starts from an empty directory, seeded from the restored `public/` plus the raw snapshot, then only posts modified since the last build are re-fetched (`modified_after`). `incremental_builder.py` uses BLAKE2b hashes to skip unchanged content. If any URL fails to fetch, the watermark is held so the next build retries it; if listing what changed fails, the build fails. Only uploads a page references are downloaded (src, srcset, href, meta, JSON-LD), never the whole media library. Then `make derived`: `/markdown/`, `/api/` and `llms.txt`; then `make prune-media` (`prune_unreferenced_media.py`) deletes every upload nothing in the site references, so images attached only to drafts, unused sizes and files carried forward by the seed never ship. It refuses to delete more than 75% of uploads.
3. **Optimise** (`make optimize`), in this order:
   - **Images** (`optimize_images.py`) — AVIF + WebP (4 parallel workers), cached in `.image_optimization_cache/optimization_cache.json`; derivatives from the previous build are reused. OG cards are excluded.
   - **Internal links** (`internal_links.py`) — one contextual link per orphan post. Before CSS: its `internal-related-link` class has to be on the page when unused rules are pruned.
   - **CSS** (`optimize_css.py`) — removes unused selectors and minifies, in one pass.
   - **HTML, single pass** (`html_transformer.py`) — one parse per file running the passes from `fix_seo_issues.py` (title length, meta description scoped to `<article>`/`<main>`, H1 dedup), `convert_images_to_picture.py` (`<img>` → `<picture>`), `enhance_html_performance.py` (LCP `fetchpriority`, lazy loading, preconnect), `extract_critical_css.py` (critical CSS for the still-async sheets: rules whose selectors match an element in the first screen — body start to ~100 elements into `<main>`, footer excluded — inlined as one `<style data-critical-for>` right before each sheet's `<link>` so cascade order matches the final page; 16 KB cap; runs after small WP sheets are inlined in full) and `minify_html.py`. Skips the self-contained pages listed by `site_layout.py`. Pages run in worker processes (one per core, max 8; `HTML_TRANSFORM_WORKERS=1` for serial): every pass reads only its own page plus stylesheets and images, and per-page counters are merged back in file order. Keep it that way — a pass that reads or writes another page, or keeps state across pages, breaks under parallelism.
   - **Self-contained pages** (`make pages`) — standalone tools, `/changelog/` (Lighthouse history read from the previous site), `/stats/`.
   - **OG images**, then **path manifest + 404 + stamped `_worker.js`** (needs every page), **font subset** (needs every page's text; the full masters are `scripts/assets/fonts/`, subset in place in the output. The generator copies a master only when the output has no font yet, so the seeded subsets survive and `assets/fonts/.subset-cache.json` can skip re-subsetting; `assets/fonts/.subset-pages.json` keeps each page's content hash and characters, so only changed pages are re-parsed), **JS minify**, then **unreferenced stylesheets** (`prune_unreferenced_assets.py`): deletes `assets/**/*.css` no page links. The generator extracts inline `<style>` to `assets/css/` and the transformer inlines the small ones back, so those files would otherwise pile up through the seed; the next build re-transforms from the raw snapshot, which keeps its own copy. Refuses if no stylesheet is referenced at all.
4. **Validate** — Playwright UI smoke tests (a UI failure blocks), then `validate_html.py`, `validate_deployment.py` (AVIF/WebP, `<picture>`, Worker stamp, budgets, `_redirects` limit), `validate_seo.py` (sitemap not shrunk vs the previous build), `validate_content_leaks.py`, with the non-blocking content quality report (`content_validator.py`) alongside; SEO drift (non-blocking).
5. **Finalize** (`finalize_output.py`) — IndexNow key, `security.txt`, absolute → relative URLs, then `csp_hashes.py` adds the SHA-256 of every inline script and inline event handler in the final HTML to `script-src` in the built `_headers` and `_worker.js`. Browsers that understand hashes then ignore the `'unsafe-inline'` kept in the source as a CSP1 fallback, so an injected inline script is refused. The last write: after validation, because the validators expect the absolute URLs a fresh build produces, and hashes are of the exact bytes shipped. It fails the build on a `javascript:` URL, or if the CSP line would pass Pages' 2,000-character limit (move big or per-page inline scripts into `.js` files). Inline `on*=` handlers built in JS at runtime can't be hashed: use `addEventListener`.
6. **Publish** — `static-output` moves to `public/`; build caches commit to main; `public/` goes as a fresh parentless commit force-pushed (with lease) to `site`, which triggers the Cloudflare Pages deploy.
7. **Post-deploy** — wait for the Pages deployment, then search index → Workers KV (`SEARCH_INDEX`), selective KV cache purge for changed HTML pages, edge cache purge (fixed-URL assets, plus every non-HTML file the deploy deleted, via `purge_deleted_files.py` — `/wp-content/*` is cached for a year), IndexNow for the changed pages, Slack.

There is **no pre-compression stage**: Cloudflare compresses at the edge and Pages never serves `.br`/`.gz` sidecars in place of the original (they were only downloadable as separate files, `_worker.js.br` included). Don't reintroduce one.

If you're touching anything in stage 3, run `make optimize` after a `make generate` to verify locally.

### Key cross-cutting pieces

- **`scripts/ci/*.sh`** — the longer `deploy-static-site.yml` step bodies (generate, optimise images, publish to `site`, wait for the Pages deployment, KV purge). They read their inputs from the step's `env:`; shellcheck (warning level) runs on them in `python-checks.yml`, and `tests/test_ci_publish_site.py` exercises the publish/lease logic against throwaway repos. The workflow never resets the checkout mid-run: the build-cache commit is made on the checked-out commit and rebased onto main if main moved.
- **`scripts/config.py`** — single source of truth for URLs/domains. Never hardcode `jameskilby.co.uk`, `wordpress.jameskilby.cloud`, `jkcoukblog.pages.dev`, `ollama.jameskilby.cloud`, or `plausible.jameskilby.cloud` anywhere else. Edit `Config` and import from it.
- **`_worker.template.js`** — the Advanced Mode Worker. Gets copied to `public/_worker.js` during deploy. Owns: KV HTML cache (smart TTL — 5 min homepage, 15 min recent posts, 1 hr older; **absolute expiry**, view-count updates do not reset the clock), `/markdown/` and `/api/` routing, security headers, view tracking, selective purge.
- **KV namespaces** — `HTML_CACHE` and `SEARCH_INDEX`. Bindings are configured in the Cloudflare Pages dashboard (Settings → Functions → KV namespace bindings) — `wrangler.toml` only documents the IDs for ad-hoc `wrangler kv:*` commands. The Advanced Mode Worker reads them via `env.HTML_CACHE` / `env.SEARCH_INDEX` at runtime.
- **No Pages Functions, no standalone route Worker.** The repo previously had a Pages Function middleware (`functions/_middleware.js`) and a separate route-bound Worker (`workers/html-cache-kv.js`); both were dead code shadowed by the Advanced Mode Worker and have been removed. Don't reintroduce them — Cloudflare Pages ignores `functions/` whenever `public/_worker.js` exists, and there's no `wrangler deploy` step in CI for a route-bound worker. Some unrelated workers (search API, Slack notifier) still live in `workers/`.
- **`_headers`** — static Cloudflare Pages header rules, copied into the build by `site_artifacts_builder.py`, and the **source of truth for the CSP**. Pages doesn't apply `_headers` to Responses the Worker builds itself, so the Worker re-applies the security headers and gets the CSP line stamped in at build time.
- **`content_dates.py`** — pins each page's modified dates (sitemap `lastmod`, JSON-LD `dateModified`, `article:modified_time`/`og:updated_time`, byline) to the last *substantive* text change, so WordPress bulk edits (link/typo sweeps) don't bump them. Its ledger ships in the site as `/content-dates.json` and is read back from `public/` next build; `data/content-dates-seed.json` (from `bootstrap_content_dates.py`, WP revisions) covers URLs the ledger hasn't seen.
- **`data/redirects.json`** — data-driven 301s stamped into the Worker by `stamp_worker_manifest.py`, which fails the deploy if a source is a live page or a target isn't. `scripts/report_404s.py` proposes entries from the Plausible `404` goal; `monthly-seo-report.yml` writes `docs/seo/monthly/<YYYY-MM>.md` (GSC + Plausible) on the 5th.
- **`incremental_builder.py`** — BLAKE2b content hashing that drives the "skip unchanged" behaviour across the pipeline. Cache invalidation bugs almost always trace back here, to `.image_optimization_cache/`, or to the seed restored from the `site` branch. A change to `wp_to_static_generator.py` or any local module it imports (found by following its imports) invalidates the whole cache, so generator and chrome changes reach every page on the next deploy. `force-full-deploy.yml` (also every Sunday) clears the incremental caches for anything else, such as a WordPress-side template change.

### Cloudflare topology

```
Reader → jameskilby.co.uk → CF Pages (site branch: public/) ← Advanced Mode Worker (_worker.js)
                                                  ↑ KV: HTML_CACHE, SEARCH_INDEX
Self-hosted runner → wordpress.jameskilby.cloud (CF Access protected) → REST API → generate
```

The self-hosted runner is required because the WordPress instance is behind Cloudflare Access — a generic GitHub-hosted runner cannot reach it.

## Conventions

- **Python 3.11+**, 4-space indent, snake_case file/function names. Each script in `scripts/` is single-purpose and runnable standalone (`python3 scripts/foo.py [args]`).
- **Commit prefixes** in use: `feat:`, `fix:`, `docs:`, `chore:`, `debug:`, `revert:` (emoji optional). Auto-pipeline commits on main use `chore(build): update build caches - <date>`.
- **Secrets** are environment variables / GitHub Secrets. The `.git-hooks/pre-commit` hook runs `gitleaks protect --staged` before every commit — enable it with `git config core.hooksPath .git-hooks`. Allowlist false positives in `.gitleaks.toml`, do not bypass with `--no-verify`.
- **If a PR changes anything that lands in `public/`**, call it out explicitly in the PR description — the deploy summary's diff stat is the only record of what the next build changed.

## Documentation

`docs/README.md` is the documentation hub; deeper references live in `docs/DEPLOYMENT.md`, `docs/OPTIMIZATION.md`, `docs/IMAGE_OPTIMIZATION.md`, `docs/SEO.md`, `docs/PAGES_KV_SETUP.md`. Read these before making non-trivial changes to the corresponding subsystem.
