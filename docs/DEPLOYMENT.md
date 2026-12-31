# Deployment

How the site gets from WordPress to `jameskilby.co.uk`: the build-and-deploy
workflow, where the built site lives, the Cloudflare Worker in front of it, and
how to roll back. The workflow file itself
(`.github/workflows/deploy-static-site.yml`) is the source of truth — every
step carries a comment explaining why it exists. Every build step is a
**Makefile target** (`make derived`, `make optimize-css`, …), so `make build`
runs the same commands in the same order locally; the order is pinned by
`tests/test_pipeline_order.py`. The longer step bodies live in `scripts/ci/`
(`generate_site.sh`, `optimize_images.sh`, `publish_site.sh`,
`wait_for_pages_deploy.sh`, `kv_purge.sh`).

## Table of Contents
- [Overview](#overview)
- [The site branch](#the-site-branch)
- [Build and deploy workflow](#build-and-deploy-workflow)
- [Runners](#runners)
- [Caches between runs](#caches-between-runs)
- [Cloudflare Pages Advanced Mode Worker](#cloudflare-pages-advanced-mode-worker)
- [Rollback](#rollback)
- [Other deploy-related workflows](#other-deploy-related-workflows)
- [Secrets](#secrets)
- [Troubleshooting](#troubleshooting)

---

## Overview

```
WordPress (private)  ──REST──►  self-hosted runner  ──force-push──►  site branch  ──►  Cloudflare Pages  ──►  jameskilby.co.uk
wordpress.jameskilby.cloud      deploy-static-site.yml               (public/ only)     production branch     + Advanced Mode Worker
(behind Cloudflare Access)                                                              = site                + KV HTML cache
```

- **Triggers:** `repository_dispatch` (type `wordpress-update`, sent when a post
  is published) and manual `workflow_dispatch`.
- **Runner:** self-hosted — the WordPress instance is behind Cloudflare Access,
  which a GitHub-hosted runner can't reach. The Mac mini when it's free, else
  the Linux VM; see [Runners](#runners).
- **Concurrency:** group `wordpress-static-site-deploy`,
  `cancel-in-progress: false` — a second trigger queues behind the running
  build rather than cancelling it.

```bash
gh workflow run deploy-static-site.yml
```

---

## The site branch

`main` holds code. The built site lives on the **`site` branch**: one
parentless commit containing `public/`, replaced on every deploy. Cloudflare
Pages' production branch is `site` and preview deployments are off, so pushes
to `main` and PR branches don't build anything on Cloudflare.

Why: committing `public/` to `main` on every deploy grew the repository to 2 GB
of build history. `main`'s history was rewritten to remove it in November 2026.

What this means in practice:

- `public/` is gitignored on `main`. To look at the live build locally, run
  `make fetch-site` (extracts `site` into `./public`).
- `site` has no history by design — don't branch from it, merge it, or open PRs
  against it. Use [rollback](#rollback) to go back to an earlier build.
- The push is a force-push with a lease pinned to the `site` commit the build
  started from. If anything else published in between, the build fails rather
  than overwrite it.

---

## Build and deploy workflow

Two jobs. `build-and-deploy` does everything below; `spell-check` runs **after**
it (`needs: build-and-deploy`, so it doesn't compete for the runner) and is
`continue-on-error` — it never affects the deploy.

| Stage | Steps | Blocking? |
|-------|-------|-----------|
| 0. Restore | Check secrets (only `WP_AUTH_TOKEN` is required) · checkout · **restore `public/` from the `site` branch** · restore the incremental build cache and raw HTML snapshot (Actions cache) · install `jq`/`bc`/`make`/`rsync` (apt only if missing) · install Python deps (skipped when `requirements.txt` is unchanged) | Yes |
| 1. Pre-flight | `make test-csp` (Utterances, Plausible) · `make validate-source` (WordPress source health) | Yes |
| 2. Generate | `scripts/ci/generate_site.sh`: `wp_to_static_generator.py` into a fresh `./static-output`, seeded from the restored `public/` so only posts modified since the last build are re-fetched · save raw snapshot · `make derived` (markdown, `/api/`, `llms.txt`) · `make prune-media` (delete uploads nothing references: draft-only images, unused sizes) | Yes |
| 3. Optimise | In this order (the Makefile's `optimize` target explains each dependency): images → AVIF/WebP · internal links for orphan posts (before CSS pruning, which must see the class they add) · CSS unused-rule removal + minify · single-pass HTML transformer (pages in parallel, one process per core up to 8; `HTML_TRANSFORM_WORKERS` overrides) · standalone tools, `/changelog/`, `/stats/` · per-post OG images · path manifest + 404 + stamped `_worker.js` · font subset · JS minify · delete stylesheets no page links (`prune_unreferenced_assets.py`; leftovers of inline-CSS extraction the seed would otherwise carry forward) | Path manifest/Worker blocks; the rest are non-blocking — a failed pass ships that file unoptimised and is listed by "Report non-blocking step failures" |
| 4. Validate | Playwright UI smoke tests · `validate-html`, `validate-deployment` (incl. `_redirects` under the Pages 100-rule limit), `validate-seo` (sitemap compared with the previous build's), `validate-leaks` in parallel, with the content quality report alongside (reported by its own step) · SEO drift check | Validators yes; the content report is non-blocking; Playwright blocks on a failed UI test (not on browser setup problems); drift is non-blocking |
| 5. Finalize | `make finalize`: IndexNow key file, `security.txt`, absolute → relative URLs. The last write to the site; runs after validation because the validators expect the absolute URLs a fresh build produces | Yes |
| 6. Publish | Move `static-output` → `public/` · **commit build caches to `main` (if changed) and force-push `public/` to `site`** · save the incremental build cache (only after a successful publish, so a failed run never marks unpublished posts as built) | Yes |
| 7. Post-deploy | Wait for the Pages deployment of the pushed `site` commit · search index → Workers KV · purge the changed pages from the KV HTML cache (purge-all above 30 pages) · purge changed static assets, and every non-HTML file the deploy deleted, from the CDN · submit changed pages to IndexNow · report non-blocking failures · dispatch `quality-checks.yml` · Slack | Non-blocking; skipped when Pages reports the deployment failed |

There is no pre-compression stage. Cloudflare compresses responses at the edge
and Pages never serves `.br`/`.gz` sidecars in their place. The build used to
write them anyway, and they were only reachable as separate downloads (including
`/_worker.js.br`, the Worker's source).

Changed pages are found by diffing the new `site` commit against the one the
build started from, so an incremental build with one edited post purges only
the pages that actually changed.

---

## Runners

Two self-hosted runners are registered to this repo, both on the lab network:

| Runner | Labels | Runs |
|--------|--------|------|
| M1 Mac mini | `self-hosted, macOS, ARM64` | deploys, when online and idle |
| Linux VM (`uk-bhr-ghr-1`) | `self-hosted, Linux, X64` | deploys otherwise; **all** backups and rollbacks |

GitHub has no runner preference of its own: when several runners match a
job's labels, the first free one takes it. So the deploy starts with a small
`pick-runner` job on a GitHub-hosted runner (`scripts/ci/pick_deploy_runner.sh`)
that lists this repo's runners and hands the build the Mac's labels if the Mac
is online and not busy, otherwise Linux's. It never blocks a deploy: without the
token, or if the API call fails, the build goes to Linux. A deploy that has
already started on the Mac stays there; if the Mac drops out mid-run, that run
fails and the next one picks Linux.

To pin a run, for example to compare build times:

```bash
gh workflow run deploy-static-site.yml -f runner=macOS   # or Linux, or auto
```

`wordpress-backup.yml` and `rollback-site.yml` use `[self-hosted, Linux]`, so
they never land on the Mac (which also runs Plex).

**`RUNNER_STATUS_TOKEN`** — listing runners needs *Administration: Read-only*,
which `GITHUB_TOKEN` can't have. Create a fine-grained personal access token for
this repository only with that one permission and store it as the
`RUNNER_STATUS_TOKEN` secret. The runner must be registered to this repository
(Settings → Actions → Runners), not the organisation, for the repo API to list it.

### Setting up the Mac runner

The workflow steps are written to run on both (no `declare -A`, `sha256sum`
with a `shasum` fallback, apt and the Chromium `ldd` check only on Linux), but
the Mac needs these first. Homebrew's directories must come before
`/usr/bin` in the runner's PATH: macOS's own `python3` is 3.9 and the build
needs 3.11+ (the dependency step fails with a clear error otherwise).

```bash
brew install python@3.12 jq node zstd
# Register to this repo with the default labels, then run it as a service:
./config.sh --url https://github.com/jameskilbycloud/jkcoukblog --token <registration-token>
./svc.sh install && ./svc.sh start
```

- `bc`, `make` (GNU 3.81), `rsync` and `git` ship with macOS and are enough.
- `zstd` matters: `actions/cache` keys its archives by compression method, so
  without it the Mac would miss every cache the Linux runner saved (and the
  other way round) and do a full rebuild each time it switches.
- The first run installs the Python requirements and Playwright's headless
  Chromium into the runner user's home; later runs reuse them.
- An 8 GB Mac is enough: a deploy peaks at about 2 GB (four validators at
  ~300 MB each, image workers, Playwright).

---

## Caches between runs

| What | Where it persists | Notes |
|------|-------------------|-------|
| Previous build (`public/`) | `site` branch | Seed for incremental generation; source of reused AVIF/WebP; sitemap baseline |
| `.build-cache.json` | Actions cache `incremental-build-cache-<run>` | Which posts were built and when (`modified_after` for the next run) |
| `.raw-html-snapshot/` | Actions cache `raw-html-snapshot-<run>` | Pre-transform HTML/CSS, so the optimisation passes always start from the same input |
| `.image_optimization_cache/optimization_cache.json` | Git, on `main` | BLAKE2b hashes of optimised images |
| `.last_spell_check_timestamp` | Actions cache `spell-check-<sha>` (spell-check job) | Incremental spell checking; gitignored. If the cache has expired the spell check falls back to the last 3 posts |

The two Actions caches are restored by prefix, so the most recent one wins.
`force-full-deploy.yml` deletes them and triggers a deploy; the next run is a
full rebuild.

---

## Cloudflare Pages Advanced Mode Worker

**Source:** `_worker.template.js`. The build stamps it into `public/_worker.js`
(`make site-manifest`, "Path manifest, 404 page and Advanced Mode Worker"). When
`_worker.js` exists, Pages runs it for every request.

| Feature | Detail |
|---------|--------|
| KV HTML cache | Rendered HTML in the `HTML_CACHE` namespace |
| Smart TTL | Homepage 5 min · posts from this or last month 15 min · everything else 1 h |
| Absolute expiry | Set on first write; view-count updates reuse it, so popular pages don't stay cached longer |
| Fallback | Uses the Cache API when KV isn't bound |
| Purge | `POST /.purge?path=<url>` or `POST /.purge?all=true` with `X-Purge-Token` |
| Admin endpoints | `/diagnostic`, `/trace?path=<url>`, `/test` — all require the purge token |
| Also | Security headers on Worker-built responses (the CSP line is stamped in from `_headers`, which Pages doesn't apply to those), view tracking, `/markdown/` + `/api/` routing, Plausible proxy, `/api/power` (homelab power widget) |

**Bindings and secrets** (set in the Pages dashboard, not `wrangler.toml` —
see [PAGES_KV_SETUP.md](PAGES_KV_SETUP.md)):

| Name | Kind | Purpose |
|------|------|---------|
| `HTML_CACHE` | KV | HTML cache; also holds the latest power reading |
| `SEARCH_INDEX` | KV | Search index, uploaded by CI |
| `PURGE_TOKEN` | Secret | Gates `/.purge` and the admin endpoints |
| `POWER_TOKEN` | Secret | Gates `POST /api/power` ([homelab-power-widget.md](homelab-power-widget.md)) |
| `VMC_CSP_API_TOKEN` | Secret | VMware CSP API token for the `/vmc-analyzer/` Sizer proxy (`/api/sizer/*`) |
| `CF_ACCESS_TEAM_DOMAIN` | Variable | Cloudflare Access team (`<team>` or `<team>.cloudflareaccess.com`) |
| `CF_ACCESS_AUD` | Variable | Audience (AUD) tag of the Access app protecting `/api/sizer` |
| `ASSETS` | Automatic | The static files of the deployment |

Pages only picks up new variables and secrets on the **next deployment**.

**Sizer proxy (`/api/sizer/*`).** The analyzer's "Validate with official
VMware Sizer" calls these Worker routes, which spend the owner's CSP
credential, so they are owner-only: a Cloudflare Access self-hosted app on
`jameskilby.co.uk/api/sizer` allows only the owner, and the Worker also
verifies the `Cf-Access-Jwt-Assertion` JWT (signature, issuer, AUD, expiry)
on every request. If any of the three settings above is missing, the routes
return 401 rather than run. `/api/sizer/signin` is the sign-in link: Access
prompts, then it redirects back to `/vmc-analyzer/#design`. Tests:
`node --test 'tests/worker/*.test.mjs'`.

```bash
curl -X POST "https://jameskilby.co.uk/.purge?path=/2026/01/my-post/" \
  -H "X-Purge-Token: $CACHE_PURGE_TOKEN"
```

---

## Rollback

`rollback-site.yml` (manual) uses Cloudflare Pages' own deployment history:
with no input it switches production to the successful deployment before the
live one; give it a `deployment_id` to pick a specific one. It then purges the
KV HTML cache.

The rollback lasts until the next deploy, which rebuilds from `main` — revert
the change that broke the site on `main` first.

---

## Other deploy-related workflows

| Workflow | Trigger | What it does |
|----------|---------|--------------|
| `force-full-deploy.yml` | Manual · Sundays 03:00 UTC | Deletes the incremental caches, then dispatches a deploy with `force_static_purge=true`. Manual runs can set `reencode_images=true` to re-encode every AVIF/WebP from source |
| `quality-checks.yml` | Dispatched after each deploy · daily 03:00 UTC · manual | Lighthouse + live-site formatting checks against production; records scores to `data/lighthouse-latest.json` on `main` |
| `wordpress-backup.yml` | 1st + 15th of the month · manual | WordPress backup to S3 on TrueNAS: see [WordPress backups](#wordpress-backups) |

---

## WordPress backups

`wordpress-backup.yml` runs on the Linux self-hosted runner and backs up the
authoring site (WordPress is the source of truth; the built site can always be
regenerated from it, so this is the backup that matters).

What each run saves, as one `wordpress/wordpress-backup-<UTC stamp>.tar.gz` in
the S3 bucket on TrueNAS:

| Path in the archive | What | Made by |
|---|---|---|
| `database.sql.gz` | Full `mariadb-dump` of the WordPress database: users, settings, revisions, everything | `scripts/ci/wordpress_backup_db.sh` (SSH to the Docker host, `docker exec` into the DB container) |
| `posts.json`, `pages.json` | Every post and page in any status, with raw block markup (`context=edit`) | `scripts/backup_wordpress_content.py` |
| `categories.json`, `tags.json` | Taxonomies | ″ |
| `media/media_index.json`, `media/files/wp-content/uploads/…` | Media library metadata and every uploaded file | ″ |

The upload is checked by size, and the object carries its SHA-256 as
`x-amz-meta-sha256`. Each run posts success or failure to `#web` in Slack.

Retention is handled outside this repo. TrueNAS's S3 has no lifecycle rules,
so a scheduled workflow in the lab's infrastructure repo
(`jameskilbycloud/docker`, `s3-lifecycle.yml`) deletes archives older than 365
days and reports deletions to `#web`. Each archive is a full backup, so
expiring old ones never removes anything a newer one needs.

**Never as a GitHub artifact.** This repo is public, and artifacts of a public
repo can be downloaded by any signed-in GitHub user. Backups contain drafts
and the database, so they stay in the lab.

**Configuration** (repo secrets, plus one variable):

| Name | Kind | What |
|---|---|---|
| `WP_AUTH_TOKEN` | secret | REST export (same token as the deploy) |
| `WP_SSH_HOST` | secret | Docker host the database runs on |
| `WP_SSH_KEY` | secret | Dedicated backup key (`jkcoukblog-wordpress-backup`), in that host's `authorized_keys` with `restrict` |
| `WP_SSH_KNOWN_HOSTS` | secret | The host's verified key lines; the host key is always checked |
| `WP_SSH_USER`, `WP_DB_CONTAINER` | secret, optional | Default: the runner's user, and the one running mariadb/mysql container |
| `S3_ENDPOINT`, `S3_REGION`, `S3_ACCESS_KEY`, `S3_SECRET_KEY` | secret | S3 on TrueNAS, with a key scoped to the bucket |
| `S3_TLS_PINNED_PUBKEY` | secret, optional | Public-key pin for TrueNAS's self-signed certificate. Re-pin if the certificate is regenerated (command in `upload_backup_s3.sh`) |
| `S3_BUCKET` | **variable** | Bucket name; a variable because as a secret it is masked in every log |

A missing setting fails the run instead of producing a partial backup.

### Restoring

1. Download and unpack the archive, e.g. with the bucket's web UI or any S3
   client, then `tar -xzf wordpress-backup-<stamp>.tar.gz`.
2. **Whole site:** load the database into the DB container and put the media
   back:
   ```bash
   gunzip -c <stamp>/database.sql.gz \
     | docker exec -i <db-container> sh -c 'MYSQL_PWD="$MYSQL_ROOT_PASSWORD" mariadb -uroot'
   rsync -a <stamp>/media/files/wp-content/uploads/ <wordpress volume>/wp-content/uploads/
   ```
   The dump includes `CREATE DATABASE`/`DROP TABLE`, so it replaces the
   current database. Take a fresh dump first if anything since the backup
   matters.
3. **One post or page:** take its raw content from `posts.json` or
   `pages.json` (`content.raw`) and paste it into the editor's code view, or
   `POST` it back through the REST API. Items marked
   `"_backup_context": "view"` are ones the backup account can read but not
   edit (the privacy policy page, which only administrators can edit). They
   have no `content.raw`, so take those from the database dump.

The JSON export covers posts in every status except trash and auto-drafts,
which only the database dump has. WordPress's recorded media `filesize` is
often larger than the file: images were compressed on disk after upload, and
the backup copies match the server byte for byte.

**Trial restore (31 Dec 2026)** of the first S3 backup into a throwaway
`mariadb:11.8` plus `wordpress:7.2-apache`:
- The archive matched its stored SHA-256, and the dump loaded with no errors
  (21 tables).
- The restored database held the same posts as the export (76 published,
  59 drafts, 1 pending), plus 15 in the trash.
- All 300 media files were present.
- WordPress served the home page and the REST API from the restored database.

Repeat it now and then. A backup that has never been restored is only a hope.

## Secrets

| Secret | Required | Used for |
|--------|----------|----------|
| `WP_AUTH_TOKEN` | Yes | WordPress REST API |
| `CLOUDFLARE_API_TOKEN` | No | KV upload, deployment polling, CDN purge, rollback |
| `CLOUDFLARE_ACCOUNT_ID` | No | Pages and KV API calls |
| `CLOUDFLARE_ZONE_ID` | No | CDN static-asset purge |
| `KV_SEARCH_INDEX_ID` | No | Search index namespace |
| `CACHE_PURGE_TOKEN` | No | `/.purge` (must match the Worker's `PURGE_TOKEN`) |
| `SLACK_WEBHOOK_URL` | No | Notifications |
| `OLLAMA_API_CREDENTIALS` | No | Spell check (`user:password`) |
| `PLAUSIBLE_SHARE_LINK` | No | `/stats/` page |
| `RUNNER_STATUS_TOKEN` | No | Lets deploys prefer the Mac runner ([Runners](#runners)); unset means Linux |

Missing optional secrets skip the step that needs them; the build still deploys.

---

## Troubleshooting

**"site branch moved since this build started"** — something else published
while this build ran (a second runner, a manual push). Re-run the workflow; it
will seed from the newer `site` commit.

**Site shows old content after a deploy**
1. Check the "Purge changed HTML from KV cache" step: did it find the deployment
   for the pushed commit, and which paths did it purge?
2. Purge by hand: `curl -X POST "https://jameskilby.co.uk/.purge?path=/your-path/" -H "X-Purge-Token: $TOKEN"`
3. In the Pages dashboard, check the latest production deployment is for the
   `site` commit in the step summary.

**A change to a template or script didn't reach old posts** — incremental builds
skip unchanged posts. Run `force-full-deploy.yml` (or wait for Sunday's).

**Images not converting to AVIF** — check the "Optimize images" step log for the
file, and that the "Install dependencies" step's Pillow AVIF check passed. To
re-encode everything, run `force-full-deploy.yml` with `reencode_images=true`
(allow a few hours: it holds the deploy queue until it finishes).

**WordPress source validation fails**
```bash
curl -H "Authorization: Basic $WP_AUTH_TOKEN" \
  "https://wordpress.jameskilby.cloud/wp-json/wp/v2/posts?per_page=1"
```

```bash
gh run list --workflow=deploy-static-site.yml
gh run view <run-id> --log
gh run rerun <run-id> --failed
```

---

## Related Documentation
- [Main README](../README.md)
- [OPTIMIZATION.md](OPTIMIZATION.md)
- [PAGES_KV_SETUP.md](PAGES_KV_SETUP.md)
- [homelab-power-widget.md](homelab-power-widget.md)
