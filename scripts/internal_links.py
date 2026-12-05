#!/usr/bin/env python3
"""Contextual internal-linking pass for orphan posts.

SEO finding #17 (2026-08 triage): 13 posts receive **zero inbound editorial
links from other post bodies**. They still get home/archive/category links and
the appended "Related posts" block, but no *contextual* in-content link — the
kind that actually carries topical link equity and that Google weights most.

This pass closes that gap deterministically, at build time:

  1. build_inbound_graph()  — parse every post's ``.entry-content`` prose and
     record which posts link to which (footer "related-posts" block excluded,
     so it measures the same thing the triage did).
  2. find_orphans()         — posts with no inbound prose link.
  3. assign_hosts()         — give each orphan the single most topically
     relevant host post (score = 3·shared_tags + 2·shared_categories, the same
     formula add_related_posts() uses; recency breaks ties). An orphan that
     shares no tag or category with any eligible post gets NO host: an
     unrelated link (a finance post on a VPN guide) hurts readers and topical
     relevance more than a missing one helps.
  4. inject_related_link()  — add ONE contextual link at the end of the
     host's ``.entry-content``, idempotently.

The functions are pure and unit-tested; ``apply_to_output()`` wires them over a
built site directory (used both by the generator's finalize step and standalone:
``python3 scripts/internal_links.py <output_dir>``). It only ever edits the host
posts it chooses — never public/ by hand.
"""
from __future__ import annotations

import html as htmllib
import re
import sys
from pathlib import Path

try:
    from bs4 import BeautifulSoup
except ImportError:  # pragma: no cover - bs4 is a build dependency
    BeautifulSoup = None

# Marks an injected link so re-runs are idempotent and CSS can style it.
INJECTED_CLASS = "internal-related-link"

# Matches an internal post URL path: /YYYY/MM/slug/ (trailing slash optional).
_POST_PATH = re.compile(r"^/(?:19|20)\d\d/\d\d/[^/]+/?$")


def normalise_post_url(href: str) -> str | None:
    """Return the canonical ``/YYYY/MM/slug/`` path for an internal post href,
    or None if the href is not an internal post link."""
    if not href:
        return None
    p = href.split("#", 1)[0].split("?", 1)[0]
    for prefix in ("https://jameskilby.co.uk", "https://jkcoukblog.pages.dev",
                   "http://jameskilby.co.uk"):
        if p.startswith(prefix):
            p = p[len(prefix):]
    if not p.startswith("/"):
        return None
    if not _POST_PATH.match(p):
        return None
    return p if p.endswith("/") else p + "/"


def body_post_links(html: str) -> set:
    """Internal post URLs linked from a post's editorial *body* — the
    ``<article>`` element (its ``.entry-content`` prose plus the appended
    related-posts block). Site header/nav/footer and archive/category listing
    links live outside ``<article>`` and are deliberately excluded, matching the
    triage's "post-to-post body link" measure. Falls back to ``.entry-content``
    then ``<main>`` when a theme omits ``<article>``."""
    if BeautifulSoup is None:  # pragma: no cover
        return set()
    soup = BeautifulSoup(html, "html.parser")
    scope = soup.find("article") or soup.select_one(".entry-content") or soup.find("main")
    if scope is None:
        return set()
    out = set()
    for a in scope.find_all("a", href=True):
        u = normalise_post_url(a["href"])
        if u:
            out.add(u)
    return out


def build_inbound_graph(posts: dict) -> dict:
    """posts: {url: html}. Return {url: set(urls that link to it in their body)}.

    Only genuine post-to-post links inside the source's ``<article>`` count."""
    known = set(posts)
    inbound = {u: set() for u in posts}
    for src, html in posts.items():
        for tgt in body_post_links(html):
            if tgt in known and tgt != src:
                inbound[tgt].add(src)
    return inbound


def find_orphans(inbound: dict) -> list:
    """Posts with zero inbound prose links, in stable (sorted) order."""
    return sorted(u for u, srcs in inbound.items() if not srcs)


def _relevance(a: dict, b: dict) -> int:
    return 3 * len(a["tags"] & b["tags"]) + 2 * len(a["cats"] & b["cats"])


def assign_hosts(orphans: list, index: dict, exclude_hosts: set | None = None) -> dict:
    """For each orphan pick the single most relevant host post.

    index: {url: {'cats': set, 'tags': set, 'date': str}}.
    Score = 3·shared_tags + 2·shared_cats; newer date then URL break ties.
    Orphans with no tag or category in common with any eligible post are left
    out of the result (see unmatched_orphans()).
    exclude_hosts: URLs never eligible as hosts (e.g. the orphan set itself, to
    avoid linking orphans from other orphans)."""
    exclude = set(exclude_hosts or ())
    result = {}
    for orphan in orphans:
        if orphan not in index:
            continue
        oe = index[orphan]
        best = None  # (score, date, url)
        for url, e in index.items():
            if url == orphan or url in exclude:
                continue
            score = _relevance(oe, e)
            key = (score, e.get("date", ""), url)
            if best is None or key > best:
                best = key
        if best and best[0] > 0:
            result[orphan] = best[2]
    return result


def strip_injected(html: str):
    """Remove every previously injected related-link paragraph. Returns
    (new_html, changed). Incremental builds copy unchanged pages from the last
    deploy, so without this an old or misplaced link would never go away."""
    if BeautifulSoup is None or INJECTED_CLASS not in html:  # pragma: no cover
        return html, False
    soup = BeautifulSoup(html, "html.parser")
    found = soup.select("p." + INJECTED_CLASS)
    for p in found:
        p.decompose()
    return (str(soup), True) if found else (html, False)


def _already_links(entry, orphan_url: str) -> bool:
    for a in entry.find_all("a", href=True):
        if normalise_post_url(a["href"]) == orphan_url:
            return True
    return False


def inject_related_link(html: str, orphan_url: str, orphan_title: str):
    """Append one contextual link to `orphan_url` at the end of the host's
    ``.entry-content``, so it never interrupts the post's intro. Returns
    (new_html, changed). Idempotent: a no-op if that link is already present."""
    if BeautifulSoup is None:  # pragma: no cover
        return html, False
    soup = BeautifulSoup(html, "html.parser")
    entry = soup.select_one(".entry-content")
    if entry is None:
        return html, False
    if _already_links(entry, orphan_url):
        return html, False

    p = soup.new_tag("p")
    p["class"] = [INJECTED_CLASS]
    label = soup.new_string("Related: ")
    a = soup.new_tag("a", href=orphan_url)
    a.string = orphan_title or orphan_url
    p.append(label)
    p.append(a)

    entry.append(p)
    return str(soup), True


# --------------------------------------------------------------------------
# Wiring over a built output directory
# --------------------------------------------------------------------------
def _post_files(output_dir: Path) -> dict:
    """{url: Path} for every built post page (/YYYY/MM/slug/index.html)."""
    out = {}
    for f in output_dir.glob("[12][0-9][0-9][0-9]/[0-1][0-9]/*/index.html"):
        rel = "/" + f.parent.relative_to(output_dir).as_posix() + "/"
        if _POST_PATH.match(rel[:-1]) or _POST_PATH.match(rel):
            out[rel] = f
    return out


def _taxonomy_from_html(html: str) -> dict:
    cats = set(re.findall(r"/category/([a-z0-9-]+)/", html))
    tags = set(re.findall(r"/tag/([a-z0-9-]+)/", html))
    mt = re.search(r"<title>(.*?)</title>", html, re.S)
    title = htmllib.unescape((mt.group(1) if mt else "")).split("|")[0].split(" - James Kilby")[0].strip()
    return {"cats": cats, "tags": tags, "title": title, "date": ""}


def _write_changed(files: dict, htmls: dict, original: dict, touched: set) -> None:
    """Write back only pages whose bytes differ from what was read, so a re-run
    that re-injects the same link leaves the file untouched."""
    for u in touched:
        if htmls[u] != original[u]:
            files[u].write_text(htmls[u], encoding="utf-8")


def apply_to_output(output_dir, index: dict | None = None, log=print,
                    unmatched: list | None = None) -> list:
    """Add a contextual inbound link to every orphan post under `output_dir`.

    index (optional): {url: {'cats','tags','date','title'}} — the generator
    passes its authoritative post_index. When omitted, taxonomy/title are
    derived from the built HTML (used by the standalone entry point).

    Returns the list of (orphan_url, host_url) links present after the pass. Orphans with
    no topically related host are appended to `unmatched` when it is given.
    """
    output_dir = Path(output_dir)
    files = _post_files(output_dir)
    if not files:
        return []
    htmls = {u: p.read_text(encoding="utf-8", errors="replace") for u, p in files.items()}
    original = dict(htmls)

    # Start from editorial links only: drop links injected by earlier builds so
    # each run re-decides every host (and old placements get cleaned up).
    stripped = set()
    for u in htmls:
        new_html, changed = strip_injected(htmls[u])
        if changed:
            htmls[u] = new_html
            stripped.add(u)

    if index is None:
        index = {u: _taxonomy_from_html(h) for u, h in htmls.items()}
    else:
        # Restrict to posts we actually have files for; carry titles from HTML
        # when the index entry lacks one.
        index = {u: dict(e) for u, e in index.items() if u in files}
        for u, e in index.items():
            e.setdefault("title", _taxonomy_from_html(htmls[u])["title"])
            e["cats"] = set(e.get("cats", ()))
            e["tags"] = set(e.get("tags", ()))

    inbound = build_inbound_graph(htmls)
    orphans = [o for o in find_orphans(inbound) if o in index]
    if not orphans:
        _write_changed(files, htmls, original, stripped)
        log("🔗 Internal links: no orphan posts — nothing to do.")
        return []

    mapping = assign_hosts(orphans, index, exclude_hosts=set(orphans))
    skipped = sorted(set(orphans) - set(mapping))
    if unmatched is not None:
        unmatched.extend(skipped)
    for o in skipped:
        log(f"   ⏭️  {o}: no post shares a tag or category — left unlinked")
    applied = []
    for orphan, host in sorted(mapping.items()):
        if host not in files:
            continue
        title = index.get(orphan, {}).get("title") or orphan
        new_html, changed = inject_related_link(htmls[host], orphan, title)
        if changed:
            htmls[host] = new_html
            stripped.add(host)
            applied.append((orphan, host))
            log(f"   🔗 {host}  →  {orphan}")
    _write_changed(files, htmls, original, stripped)

    # GUARD — re-read from disk and confirm the deployed reality, not the
    # in-memory DOM. Reason this exists: the earlier in-generator injection
    # logged "N/N linked" from the pre-transform DOM, but incremental-skip /
    # snapshot / transform interactions dropped some links from the files that
    # actually shipped. Running this pass post-transform and verifying against
    # the bytes on disk makes the count trustworthy.
    remaining = [o for o in verify(output_dir, log=lambda *a: None) if o not in skipped]
    if remaining:
        log("   ⚠️  INTERNAL-LINK GUARD FAILED — %d orphan(s) still have NO "
            "inbound body link in the on-disk output:" % len(remaining))
        for o in remaining:
            log("        ✗ " + o)
    log("🔗 Internal links: linked %d, %d orphan(s) unlinked after verify, "
        "%d with no related host." % (len(applied), len(remaining), len(skipped)))
    return applied


def verify(output_dir, log=print) -> list:
    """Re-read the built output and return orphan posts that STILL have no
    inbound post-to-post body link. Empty list == every post is linked."""
    output_dir = Path(output_dir)
    files = _post_files(output_dir)
    if not files:
        return []
    htmls = {u: p.read_text(encoding="utf-8", errors="replace") for u, p in files.items()}
    remaining = find_orphans(build_inbound_graph(htmls))
    if remaining:
        log("⚠️  %d orphan post(s) with no inbound body link:" % len(remaining))
        for o in remaining:
            log("     ✗ " + o)
    else:
        log("✅ every post has an inbound body link.")
    return remaining


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser(description="Contextual internal links for orphan posts.")
    ap.add_argument("output_dir", nargs="?", default="public")
    ap.add_argument("--verify-only", action="store_true",
                    help="only report orphans, do not inject")
    args = ap.parse_args()
    unmatched: list = []
    if args.verify_only:
        remaining = verify(args.output_dir)
    else:
        apply_to_output(args.output_dir, unmatched=unmatched)
        # Orphans with no related host are expected to stay unlinked.
        remaining = [o for o in verify(args.output_dir) if o not in unmatched]
    if remaining:
        print("\n❌ %d orphan post(s) still unlinked — internal-linking guard "
              "failed." % len(remaining))
        sys.exit(1)
    if unmatched:
        print("\n✅ Done — every orphan with a related post is linked; %d left "
              "unlinked (no post shares a tag or category)." % len(unmatched))
    else:
        print("\n✅ Done — all orphan posts have an inbound internal link.")
