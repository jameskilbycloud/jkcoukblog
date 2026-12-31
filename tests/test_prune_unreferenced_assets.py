"""Stylesheets nothing links are removed from the build; used ones never are.

The generator extracts inline <style> blocks to assets/css/*.css and the
HTML transformer inlines the small ones back, leaving the extracted file
behind. The seed carried every superseded hash forward, so the live site
held 19 stylesheets (79 KB) that no page linked, plus an unlinked
assets/fonts/fonts.css. prune_unreferenced_assets.py deletes them as the
last optimisation step.
"""

import prune_unreferenced_assets as prune


def _site(tmp_path, html, sheets, extra=None):
    site = tmp_path / 'site'
    (site / 'assets' / 'css').mkdir(parents=True)
    (site / 'index.html').write_text(html)
    for rel, body in sheets.items():
        p = site / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(body)
    for rel, body in (extra or {}).items():
        (site / rel).write_text(body)
    return site


def _left(site):
    return sorted(p.relative_to(site).as_posix() for p in (site / 'assets').rglob('*.css'))


def test_removes_unlinked_and_keeps_linked(tmp_path):
    site = _site(tmp_path,
                 '<link rel="stylesheet" href="/assets/css/brutalist-theme.css">',
                 {'assets/css/brutalist-theme.css': 'body{}',
                  'assets/css/wp-block-table-inline-css-4e602cd0.min.css': 'table{}',
                  'assets/fonts/fonts.css': '@font-face{}'})
    assert prune.main([str(site)]) == 0
    assert _left(site) == ['assets/css/brutalist-theme.css']


def test_reference_from_css_js_or_headers_keeps_a_sheet(tmp_path):
    site = _site(tmp_path,
                 '<link rel="stylesheet" href="/assets/css/main.css">',
                 {'assets/css/main.css': '@import url(imported.css);',
                  'assets/css/imported.css': 'a{}',
                  'assets/css/from-js.css': 'b{}',
                  'assets/css/from-headers.css': 'c{}'},
                 extra={'loader.js': "load('/assets/css/from-js.css')",
                        '_headers': '/assets/css/from-headers.css\n  Cache-Control: no-cache'})
    assert prune.main([str(site)]) == 0
    assert _left(site) == ['assets/css/from-headers.css', 'assets/css/from-js.css',
                           'assets/css/imported.css', 'assets/css/main.css']


def test_sheets_that_only_reference_each_other_are_both_removed(tmp_path):
    site = _site(tmp_path,
                 '<link rel="stylesheet" href="/assets/css/main.css">',
                 {'assets/css/main.css': 'body{}',
                  'assets/css/a.css': '@import url(b.css);',
                  'assets/css/b.css': '@import url(a.css);'})
    assert prune.main([str(site)]) == 0
    assert _left(site) == ['assets/css/main.css']


def test_most_sheets_unused_is_normal(tmp_path):
    # The real site: 19 of 22 unused. A percentage cap would always trip.
    sheets = {f'assets/css/old-{i}.css': 'x{}' for i in range(19)}
    sheets['assets/css/main.css'] = 'body{}'
    site = _site(tmp_path, '<link href="/assets/css/main.css">', sheets)
    assert prune.main([str(site)]) == 0
    assert _left(site) == ['assets/css/main.css']


def test_refuses_when_nothing_is_referenced(tmp_path):
    site = _site(tmp_path, '<p>no links</p>',
                 {'assets/css/brutalist-theme.css': 'body{}',
                  'assets/css/other.css': 'a{}'})
    assert prune.main([str(site)]) == 1
    assert len(_left(site)) == 2


def test_refuses_without_html(tmp_path):
    site = _site(tmp_path, '', {'assets/css/a.css': 'a{}'})
    (site / 'index.html').unlink()
    assert prune.main([str(site)]) == 1
    assert _left(site) == ['assets/css/a.css']


def test_dry_run_deletes_nothing(tmp_path):
    site = _site(tmp_path, '<link href="/assets/css/main.css">',
                 {'assets/css/main.css': 'body{}', 'assets/css/old.css': 'x{}'})
    assert prune.main([str(site), '--dry-run']) == 0
    assert _left(site) == ['assets/css/main.css', 'assets/css/old.css']
