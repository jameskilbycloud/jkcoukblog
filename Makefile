# WordPress to Static Site — Build Pipeline
#
# The pipeline is defined here once. .github/workflows/deploy-static-site.yml
# calls these targets step by step, so a local `make build` runs the same
# commands, with the same arguments, in the same order as a deploy.
#
#   make build       full pipeline (validate-source → generate → optimize → validate → finalize)
#   make help        list targets

SHELL := /bin/bash
STATIC_DIR ?= ./static-output
# Optimise/validate/serve what `make generate` just wrote. CI builds in
# static-output too and only moves it to public/ at publish time; public/ is
# gitignored (the published site lives on the site branch — see fetch-site).
OUTPUT_DIR ?= $(STATIC_DIR)
# The previously published site (CI restores it from the site branch; locally
# `make fetch-site`). Optional: read for the sitemap-shrink check and the
# Lighthouse history, never written.
PREVIOUS_DIR ?= ./public
WORKERS ?= 4

.PHONY: help build install install-dev \
        generate generate-site derived prune-media \
        optimize optimize-images internal-links optimize-css optimize-html \
        pages og-images site-manifest subset-fonts minify-js prune-assets \
        validate validate-source test-csp validate-content validate-html \
        validate-deployment validate-seo validate-leaks drift drift-snapshot \
        finalize lint test indexnow spell-check fetch-site deploy-local \
        purge-kv-cache purge-kv-cache-dry-run clean

help: ## Show available targets
	@grep -E '^[a-zA-Z_-]+:.*?## .*$$' $(MAKEFILE_LIST) | \
		awk 'BEGIN {FS = ":.*?## "}; {printf "  \033[36m%-22s\033[0m %s\n", $$1, $$2}'

# ─── Full Pipeline ────────────────────────────────────────────────

build: validate-source generate optimize validate finalize ## Full build pipeline
	@echo ""
	@echo "✅ Full build complete: $(OUTPUT_DIR) is ready to publish"

# ─── Installation ─────────────────────────────────────────────────

install: ## Install Python dependencies
	pip install -r requirements.txt

install-dev: ## Install all dependencies (including CI/dev tools)
	pip install -r requirements.txt -r requirements-dev.txt

# ─── 1. Generation ────────────────────────────────────────────────

generate: generate-site derived prune-media ## Generate the site from WordPress (requires WP_AUTH_TOKEN)

generate-site: ## WordPress REST → static HTML (CI runs scripts/ci/generate_site.sh, which seeds first)
	python3 scripts/wp_to_static_generator.py $(STATIC_DIR)

derived: ## Markdown export, /api/ JSON and llms.txt from the generated pages
	python3 scripts/markdown_exporter.py $(OUTPUT_DIR) $(OUTPUT_DIR)/markdown
	python3 scripts/markdown_api.py $(OUTPUT_DIR)/markdown $(OUTPUT_DIR)/api
	python3 scripts/generate_llms_txt.py $(OUTPUT_DIR)/markdown $(OUTPUT_DIR) --with-full

# After derived (its output may reference uploads) and before optimize-images
# (nothing is encoded only to be deleted). Removes uploads no page references,
# which an incremental build would otherwise carry forward from the seed:
# draft-only images, unused sizes. Refuses if it would remove most of them.
prune-media: ## Delete uploads nothing in the site references (DRY_RUN=1 to report only)
	python3 scripts/prune_unreferenced_media.py $(OUTPUT_DIR) $(if $(DRY_RUN),--dry-run)

# ─── 2. Optimisation ──────────────────────────────────────────────
#
# Order matters; each step relies on the ones before it:
#   optimize-images  AVIF/WebP first: optimize-html's <picture> markup points at them.
#   internal-links   Adds markup (and its CSS class) to posts, so it runs before
#                    optimize-css prunes selectors that no page uses.
#   optimize-css     Prunes + minifies stylesheets; optimize-html inlines and
#                    extracts critical CSS from the pruned result.
#   optimize-html    One parse per page: SEO, <picture>, perf hints, critical CSS, minify.
#   pages            Self-contained pages that must bypass optimize-html
#                    (standalone tools, /changelog/, /stats/).
#   og-images        Needs final titles (optimize-html's SEO pass can change them).
#   site-manifest    path-manifest.json + _worker.js: needs every page to exist.
#   subset-fonts     Needs the final text of every page.
#   minify-js        Last writer of .js files.
#   prune-assets     Deletes stylesheets no page links: last, so sheets optimize-html
#                    has just inlined are seen as unused.

optimize: optimize-images internal-links optimize-css optimize-html pages og-images site-manifest subset-fonts minify-js prune-assets ## Run all optimisation steps in order

optimize-images: ## Encode AVIF/WebP (FORCE=1 re-encodes everything)
	python3 scripts/optimize_images.py $(OUTPUT_DIR) --workers $(WORKERS) --skip-html $(if $(FORCE),--force)

internal-links: ## Contextual inbound link for each orphan post
	python3 scripts/internal_links.py $(OUTPUT_DIR)

optimize-css: ## Remove unused selectors and minify CSS
	python3 scripts/optimize_css.py $(OUTPUT_DIR)

optimize-html: ## Single-pass HTML transform (SEO + pictures + perf + critical CSS + minify)
	python3 scripts/html_transformer.py $(OUTPUT_DIR)

pages: ## Standalone tools, /changelog/ and /stats/ (stats embed needs PLAUSIBLE_SHARE_LINK)
	python3 scripts/copy_standalone_pages.py $(OUTPUT_DIR)
	python3 scripts/generate_changelog.py $(OUTPUT_DIR) $(if $(wildcard $(PREVIOUS_DIR)),--previous $(PREVIOUS_DIR))
	python3 scripts/generate_stats_page.py $(OUTPUT_DIR)

og-images: ## Per-post Open Graph images for pages on the fallback image
	python3 scripts/generate_og_images.py $(OUTPUT_DIR)

site-manifest: ## path-manifest.json, 404.html and the stamped _worker.js
	python3 scripts/generate_soft404_artefacts.py $(OUTPUT_DIR)
	python3 scripts/stamp_worker_manifest.py $(OUTPUT_DIR)

subset-fonts: ## Subset self-hosted fonts to the glyphs the site uses
	python3 scripts/subset_fonts.py $(OUTPUT_DIR)

minify-js: ## Minify JavaScript (the Worker is excluded)
	python3 scripts/minify_js.py $(OUTPUT_DIR)

prune-assets: ## Delete stylesheets under assets/ that nothing references (DRY_RUN=1 to report only)
	python3 scripts/prune_unreferenced_assets.py $(OUTPUT_DIR) $(if $(DRY_RUN),--dry-run)

# ─── 3. Validation ────────────────────────────────────────────────

validate: test-csp validate-html validate-deployment validate-seo validate-leaks ## Run all blocking validation checks

validate-source: ## Validate WordPress source health (requires WP_AUTH_TOKEN)
	python3 scripts/validate_wordpress_source.py

test-csp: ## CSP must allow Utterances and Plausible
	python3 scripts/test_csp.py

validate-content: ## Content quality report (non-blocking)
	-python3 scripts/content_validator.py $(OUTPUT_DIR)

validate-html: ## HTML structure, internal links and assets
	python3 scripts/validate_html.py $(OUTPUT_DIR)

validate-deployment: ## Images, <picture>, minification, Worker stamp, budgets, _redirects
	python3 scripts/validate_deployment.py $(OUTPUT_DIR)

validate-seo: ## SEO gate (and fail if the sitemap shrank >10% vs PREVIOUS_DIR)
	python3 scripts/validate_seo.py $(OUTPUT_DIR) $(if $(wildcard $(PREVIOUS_DIR)/sitemap.xml),--baseline-sitemap $(PREVIOUS_DIR)/sitemap.xml)

validate-leaks: ## Fail on WordPress leftovers or denylisted words in the build
	python3 scripts/validate_content_leaks.py $(OUTPUT_DIR)

drift: ## SEO drift against the committed baseline (non-blocking in CI)
	python3 scripts/drift_baseline.py --check $(OUTPUT_DIR)

drift-snapshot: ## Re-baseline SEO signals from the built site (commit the result)
	python3 scripts/drift_baseline.py --snapshot $(OUTPUT_DIR)

# ─── 4. Finalize ──────────────────────────────────────────────────

finalize: ## IndexNow key, security.txt, relative URLs — the last write before publishing
	python3 scripts/finalize_output.py $(OUTPUT_DIR)

# ─── Lint + Unit Tests (mirrors .github/workflows/python-checks.yml) ──

lint: ## Ruff + ShellCheck
	ruff check scripts/ tests/
	shellcheck -S warning scripts/*.sh scripts/ci/*.sh

test: ## pytest unit tests + Worker tests
	pytest tests/ -v
	node --test 'tests/worker/*.test.mjs'

# ─── Post-Deploy / Monitoring ─────────────────────────────────────

indexnow: ## Submit every indexable page to IndexNow (CI submits only changed pages)
	python3 scripts/submit_indexnow.py $(OUTPUT_DIR)

SPELL_POSTS ?= 3

spell-check: ## AI spell check the last SPELL_POSTS posts (requires WP_AUTH_TOKEN + OLLAMA_API_CREDENTIALS)
	python3 scripts/ollama_spell_checker.py $(SPELL_POSTS)

# ─── Local Development ───────────────────────────────────────────

fetch-site: ## Extract the published site (site branch) into ./public for inspection
	git fetch --depth=1 origin site
	rm -rf ./public
	git archive FETCH_HEAD public | tar -x
	@echo "✅ ./public = site@$$(git rev-parse --short FETCH_HEAD) — serve it with: make deploy-local OUTPUT_DIR=./public"

deploy-local: ## Start local preview server on port 8080
	@echo "Starting local server at http://localhost:8080"
	python3 -m http.server 8080 --directory $(OUTPUT_DIR)

purge-kv-cache: ## Bulk-delete all html:* entries from HTML_CACHE KV (requires CLOUDFLARE_API_TOKEN + CLOUDFLARE_ACCOUNT_ID)
	python3 scripts/purge_html_kv_cache.py

purge-kv-cache-dry-run: ## Preview what purge-kv-cache would delete (no changes)
	python3 scripts/purge_html_kv_cache.py --dry-run

clean: ## Remove temporary build artifacts
	rm -rf $(STATIC_DIR)
	rm -f validation-report.json indexnow-submission.json wordpress-source-validation.json optimization-results.json
	@echo "✅ Build artifacts cleaned"
