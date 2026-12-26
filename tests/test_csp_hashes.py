"""The CSP hashes added at finalize must match what a browser computes."""

import json

import pytest

import csp_hashes
from csp_hashes import CspError, collect, csp_hash, stamp, with_hashes

WORKER = 'const CSP = /*__CSP_FROM_HEADERS_START__*/null/*__CSP_FROM_HEADERS_END__*/;\n'
HEADERS = ("/*\n  Content-Security-Policy: default-src 'self'; script-src 'self' 'unsafe-inline' "
           "cdn.example; object-src 'none'\n/wp-content/*\n  ! Content-Security-Policy\n")


def _site(tmp_path, pages):
    for rel, body in pages.items():
        f = tmp_path / rel
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(body, encoding='utf-8')
    (tmp_path / '_headers').write_text(HEADERS)
    (tmp_path / '_worker.js').write_text(WORKER)
    return tmp_path


def test_hash_matches_the_csp_spec_example():
    # CSP Level 2, "Hash usage for script elements".
    assert csp_hash("alert('Hello, world.');") == "'sha256-qznLcsROx4GACP2dm0UCKCzCG+HiZ1guq6ZZDob/Tng='"


def test_collects_executable_scripts_and_handlers_but_not_data_blocks(tmp_path):
    site = _site(tmp_path, {'index.html': (
        '<script>a()</script>'
        '<script type="module">b()</script>'
        '<script type="speculationrules">{"prefetch":[]}</script>'
        '<script type="application/ld+json">{"@type":"Thing"}</script>'
        '<script src="/x.js"></script>'
        '<link rel="preload" onload="this.onload=null;this.rel=&#39;stylesheet&#39;">')})
    scripts, handlers, _ = collect(site)
    assert scripts == {csp_hash('a()'), csp_hash('b()'), csp_hash('{"prefetch":[]}')}
    # Entities in attribute values are decoded before hashing, as in a browser.
    assert handlers == {csp_hash("this.onload=null;this.rel='stylesheet'")}


def test_script_text_is_hashed_raw_with_newlines_normalised(tmp_path):
    site = _site(tmp_path, {'index.html': '<script>if (a &amp;&amp; b)\r\n  c();</script>'})
    scripts, _, _ = collect(site)
    assert scripts == {csp_hash('if (a &amp;&amp; b)\n  c();')}


def test_javascript_urls_fail_the_build(tmp_path):
    site = _site(tmp_path, {'index.html': '<a href="javascript:void(0)">x</a>'})
    with pytest.raises(CspError, match='javascript:'):
        collect(site)


def test_with_hashes_replaces_old_hashes_and_keeps_other_directives():
    old = "default-src 'self'; script-src 'self' 'unsafe-hashes' 'sha256-old='; object-src 'none'"
    new = with_hashes(old, {"'sha256-b='", "'sha256-a='"}, {"'sha256-h='"})
    assert new == ("default-src 'self'; script-src 'self' 'unsafe-hashes' 'sha256-a=' 'sha256-b=' "
                   "'sha256-h='; object-src 'none'")
    assert with_hashes(new, {"'sha256-a='"}, set()) == \
        "default-src 'self'; script-src 'self' 'sha256-a='; object-src 'none'"


def test_stamp_writes_the_same_policy_to_headers_and_worker(tmp_path):
    site = _site(tmp_path, {'index.html': '<script>a()</script>', 'b/index.html': '<script>a()</script>'})
    policy = stamp(site)
    assert f"script-src 'self' 'unsafe-inline' cdn.example {csp_hash('a()')}" in policy
    headers = (site / '_headers').read_text()
    assert f'  Content-Security-Policy: {policy}\n' in headers
    assert '  ! Content-Security-Policy\n' in headers          # detach rules untouched
    assert json.dumps(policy) in (site / '_worker.js').read_text()
    assert stamp(site) == policy                               # idempotent


def test_stamp_refuses_a_header_line_pages_would_ignore(tmp_path, monkeypatch):
    monkeypatch.setattr(csp_hashes, 'MAX_HEADER_LINE', 200)
    site = _site(tmp_path, {f'p{i}/index.html': f'<script>f({i})</script>' for i in range(5)})
    with pytest.raises(CspError, match='characters'):
        stamp(site)


def test_stamp_needs_the_worker_placeholder(tmp_path):
    site = _site(tmp_path, {'index.html': '<script>a()</script>'})
    (site / '_worker.js').write_text('const CSP = null;')
    with pytest.raises(CspError, match='placeholder'):
        stamp(site)


def test_standalone_pages_use_the_self_hosted_fonts():
    from site_fonts import font_face_css
    css = font_face_css()
    assert css.count('@font-face') == 6 and '/assets/fonts/' in css
    from pathlib import Path
    scripts = Path(__file__).resolve().parent.parent / 'scripts'
    for name in ('generate_changelog.py', 'generate_stats_page.py'):
        # The CSP's style-src/font-src are 'self': a third-party font CSS is blocked.
        assert 'fonts.googleapis.com' not in (scripts / name).read_text()
