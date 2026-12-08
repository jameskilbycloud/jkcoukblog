#!/usr/bin/env python3
"""
Generate the artefacts that defeat the soft-404 problem described in
docs/SEO.md > "Soft-404 guard":

  1. public/path-manifest.json     — list of every legitimate content URL
  2. public/404.html                — real 404 body served by the Worker
  3. Legacy-permalink redirect block in public/_redirects is now EMPTY —
     the flat-slug legacy redirect is handled by the Worker itself using
     PATH_MANIFEST (see _worker.template.js). Historically we wrote
     ~150 rules here, but Cloudflare Pages' free plan caps at 100 static
     redirects and silently drops the rest, producing GSC 404s on the
     alphabetical tail (post /octopus-...). Moving the lookup into the
     worker also removes the maintenance burden as new posts are added.

Run once after `make optimize` / after the static site is complete. The
deploy workflow wires this in between "generate" and the Worker copy step
so that the manifest is present before the Worker template gets stamped.

Exit codes:
  0 — success
  1 — public/ missing or empty
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

from config import Config

REPO_ROOT = Path(__file__).resolve().parents[1]
PUBLIC_DIR = Path(
    sys.argv[1] if len(sys.argv) > 1 else REPO_ROOT / "public"
).resolve()

LEGACY_REDIRECT_MARKER_START = "# --- BEGIN legacy-permalink redirects (generated) ---"
LEGACY_REDIRECT_MARKER_END = "# --- END legacy-permalink redirects (generated) ---"

YEAR_MONTH_SLUG_RE = re.compile(r"^/(\d{4})/(\d{2})/([^/]+)/?$")


# Pages the deploy workflow writes into public/ AFTER this manifest is built
# ("Generate changelog, stats, and recompress" step). Incremental builds hid
# the gap — they seed from the previous site, which already has them — but
# every full build (config/generator change, force-full-deploy, the Sunday
# run) shipped a manifest without them, and the Worker's soft-404 guard
# served /stats/ and /changelog/ as 404s until the next incremental deploy.
LATE_GENERATED_PATHS = ("/changelog", "/stats")


def collect_content_paths(public_dir: Path) -> list[str]:
    """Every URL path that resolves to a real HTML document.

    Normalised form: no trailing slash except '/'. Includes both '/foo' and
    '/foo/' semantics at lookup time (see isKnownContentPath in the Worker).
    """
    paths: set[str] = set(LATE_GENERATED_PATHS)
    for html in public_dir.rglob("*.html"):
        rel = html.relative_to(public_dir)
        if rel.name == "index.html":
            if rel.parent == Path("."):
                paths.add("/")
            else:
                paths.add("/" + rel.parent.as_posix())
        else:
            # Flat .html (unusual in this project but supported)
            paths.add("/" + rel.with_suffix("").as_posix())
    return sorted(paths)


def write_manifest(public_dir: Path, paths: list[str]) -> Path:
    manifest_file = public_dir / "path-manifest.json"
    manifest_file.write_text(json.dumps(paths, separators=(",", ":")))
    print(f"✅ path-manifest.json: {len(paths)} paths → {manifest_file}")
    return manifest_file


def write_404_html(public_dir: Path) -> Path:
    """Minimal, theme-consistent 404 body.

    Kept deliberately small (~2KB) so Cloudflare's runtime doesn't have to
    stream a huge payload for every ghost URL. The page is noindex via
    meta + X-Robots-Tag header (set by the Worker). No rel=canonical: a 404
    has no canonical, and pointing it at the homepage mixes signals.

    Analytics: the page sends one Plausible "404" custom event (Events API)
    instead of loading script.js, which would record a *pageview* for the
    missing URL — that put bot probes (/wp-login.php) and dead links (/2022/)
    into the Top Pages report as if they were content. Filter the dashboard
    by the "404" goal to see which missing URLs people actually hit.
    """
    domain = Config.get_plausible_domain()
    body = """<!doctype html>
<html lang="en-GB">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width,initial-scale=1">
  <meta name="robots" content="noindex,follow">
  <title>Not Found — James Kilby</title>
  <link rel="stylesheet" href="/assets/css/brutalist-theme.css" media="all">
  <style>
    body{background:#0a0a0a;color:#f5f5f5;font-family:-apple-system,BlinkMacSystemFont,"Segoe UI",sans-serif;margin:0;padding:2rem;display:flex;min-height:100vh;align-items:center;justify-content:center;text-align:center}
    main{max-width:40rem}
    h1{font-size:3rem;margin:0 0 1rem;letter-spacing:.02em;text-transform:uppercase}
    p{line-height:1.6;color:#bbb}
    a{color:#ff6a00;text-decoration:none;border-bottom:1px solid currentColor}
    a:hover{opacity:.8}
    ul{list-style:none;padding:0;margin:2rem 0 0}
    li{margin:.5rem 0}
  </style>
  <script data-cfasync="false">
    try {
      var e = JSON.stringify({name: '404', url: location.href, domain: '__PLAUSIBLE_DOMAIN__', referrer: document.referrer || null});
      if (!(navigator.sendBeacon && navigator.sendBeacon('/api/event', new Blob([e], {type: 'application/json'})))) {
        fetch('/api/event', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: e, keepalive: true});
      }
    } catch (_) {}
  </script>
</head>
<body>
  <main>
    <h1>404 — Page Not Found</h1>
    <p>The URL you requested is no longer on this site. The permalink structure changed a while back — old flat URLs like <code>/nutanix-ce</code> now live under dated paths like <code>/2018/01/nutanix-ce/</code>.</p>
    <ul>
      <li><a href="/">Go to the homepage</a></li>
      <li><a href="/changelog/">See what's new</a></li>
      <li><a href="/sitemap.xml">Browse the sitemap</a></li>
    </ul>
  </main>
</body>
</html>
""".replace('__PLAUSIBLE_DOMAIN__', domain)
    out = public_dir / "404.html"
    out.write_text(body, encoding="utf-8")
    print(f"✅ 404.html written: {out} ({len(body)} bytes)")
    return out


def build_legacy_redirects(paths: list[str]) -> list[str]:
    """DEPRECATED — returns an empty list.

    Historically this derived `/slug/ → /YYYY/MM/slug/` redirects from the
    content manifest and appended them to `public/_redirects`. That approach
    was silently broken by Cloudflare Pages' 100-rule limit on the free plan:
    ~50 legacy URLs (the alphabetical tail) returned 404 to Googlebot.

    The same lookup is now done at request time by the Worker via the
    SLUG_TO_DATED_PATH map derived from PATH_MANIFEST. See
    `_worker.template.js` → the "Flat-slug legacy redirect" block. No rule
    limit, and the mapping stays fresh as posts are added.

    Kept as a no-op so update_redirects() can still call it and clear the
    old marker block idempotently on the next run.
    """
    del paths  # unused
    return []


def update_redirects(public_dir: Path, rules: list[str]) -> Path:
    redirects = public_dir / "_redirects"
    existing = redirects.read_text(encoding="utf-8") if redirects.exists() else ""

    # Strip any previous generated block so reruns are idempotent.
    pattern = re.compile(
        re.escape(LEGACY_REDIRECT_MARKER_START)
        + r".*?"
        + re.escape(LEGACY_REDIRECT_MARKER_END)
        + r"\n?",
        re.DOTALL,
    )
    existing_stripped = pattern.sub("", existing).rstrip() + "\n"

    block = "\n".join(
        [
            "",
            LEGACY_REDIRECT_MARKER_START,
            "# Auto-generated by scripts/generate_soft404_artefacts.py.",
            "# Maps pre-date-prefix WordPress permalinks (/slug/) to the",
            "# current /YYYY/MM/slug/ form so external backlinks and Bing's",
            "# historical index stop 200-ing into the SPA fallback.",
            *rules,
            LEGACY_REDIRECT_MARKER_END,
            "",
        ]
    )
    redirects.write_text(existing_stripped + block, encoding="utf-8")
    print(f"✅ _redirects: {len(rules)} legacy redirects appended")
    return redirects


def main() -> int:
    if not PUBLIC_DIR.exists():
        print(f"❌ {PUBLIC_DIR} does not exist", file=sys.stderr)
        return 1

    paths = collect_content_paths(PUBLIC_DIR)
    if not paths:
        print(f"❌ {PUBLIC_DIR} contains no HTML files", file=sys.stderr)
        return 1

    write_manifest(PUBLIC_DIR, paths)
    write_404_html(PUBLIC_DIR)
    rules = build_legacy_redirects(paths)
    update_redirects(PUBLIC_DIR, rules)
    return 0


if __name__ == "__main__":
    sys.exit(main())
