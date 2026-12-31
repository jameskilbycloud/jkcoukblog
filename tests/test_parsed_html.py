"""parsed_html.parse_html_file: one parse per file, errors never cached."""

import pytest

import parsed_html
from subset_fonts import FontSpec, _combined_selector, collect_chars_for_specs


def test_same_tree_for_the_same_file(tmp_path):
    f = tmp_path / 'a.html'
    f.write_text('<html><head><title>T</title></head><body><p>x</p></body></html>', encoding='utf-8')
    first = parsed_html.parse_html_file(f)
    assert parsed_html.parse_html_file(str(f)) is first      # str or Path, same entry
    assert first.title.string == 'T'


def test_read_errors_are_raised_every_time_not_cached(tmp_path):
    missing = tmp_path / 'missing.html'
    with pytest.raises(FileNotFoundError):
        parsed_html.parse_html_file(missing)
    missing.write_text('<p>now here</p>', encoding='utf-8')
    assert parsed_html.parse_html_file(missing).p.string == 'now here'


def test_combined_selector_drops_a_bad_selector(capsys):
    spec = FontSpec(label='t', target_rel='t.woff2', master_rel='m.woff2',
                    class_selectors=('.ok', 'div[', '.also-ok span'))
    assert _combined_selector(spec) == '.ok, .also-ok span'
    assert "'div['" in capsys.readouterr().out


def test_combined_selectors_collect_the_same_chars_as_one_by_one(tmp_path):
    (tmp_path / 'index.html').write_text(
        '<html><body><div class="a">abc<span>d</span></div>'
        '<p class="b">xyz</p><p class="c">q</p></body></html>', encoding='utf-8')
    spec = FontSpec(label='t', target_rel='t.woff2', master_rel='m.woff2',
                    class_selectors=('.a', '.a span', '.b'))
    got = collect_chars_for_specs(tmp_path, [spec])['t.woff2']
    assert got == set('abcdxyz')


# ── subset_fonts per-page scan cache ──────────────────────────────────────

import subset_fonts as sf  # noqa: E402


def _site(tmp_path, pages):
    for rel, html in pages.items():
        p = tmp_path / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(html, encoding='utf-8')
    return tmp_path


SPEC = FontSpec(label='t', target_rel='t.woff2', master_rel='m.woff2',
                tag_selectors=('strong',), class_selectors=('.a',))


def _scan(site, specs=(SPEC,)):
    cache = sf._load_page_cache(site, list(specs))
    stats = {}
    chars = sf.collect_chars_for_specs(site, list(specs), cache, stats)
    sf._save_page_cache(site, cache)
    return chars['t.woff2'], stats


def test_unchanged_pages_are_not_rescanned_and_give_the_same_chars(tmp_path):
    site = _site(tmp_path, {'a/index.html': '<strong>ab</strong>', 'b/index.html': '<p class="a">c</p>'})
    first, s1 = _scan(site)
    again, s2 = _scan(site)
    assert first == again == set('abc')
    assert (s1['scanned'], s2['scanned']) == (2, 0)


def test_a_changed_page_is_rescanned(tmp_path):
    site = _site(tmp_path, {'a/index.html': '<strong>ab</strong>', 'b/index.html': '<b>x</b>'})
    _scan(site)
    (site / 'a/index.html').write_text('<strong>az</strong>', encoding='utf-8')
    chars, stats = _scan(site)
    assert chars == set('az') and stats['scanned'] == 1


def test_a_deleted_page_stops_contributing(tmp_path):
    site = _site(tmp_path, {'a/index.html': '<strong>a</strong>', 'b/index.html': '<strong>q</strong>'})
    _scan(site)
    (site / 'b/index.html').unlink()
    chars, stats = _scan(site)
    assert chars == {'a'} and stats == {'pages': 1, 'scanned': 0}


def test_changed_selectors_discard_the_cache(tmp_path):
    site = _site(tmp_path, {'a/index.html': '<strong>a</strong><i class="n">n</i>'})
    _scan(site)
    wider = FontSpec(label='t', target_rel='t.woff2', master_rel='m.woff2',
                     tag_selectors=('strong',), class_selectors=('.a', '.n'))
    chars, stats = _scan(site, (wider,))
    assert chars == set('an') and stats['scanned'] == 1


def test_parser_version_is_part_of_the_signature(monkeypatch):
    import soupsieve
    before = sf._scan_signature([SPEC])
    monkeypatch.setattr(soupsieve, '__version__', '0.0-test')
    assert sf._scan_signature([SPEC]) != before


def test_corrupt_cache_means_a_full_scan(tmp_path):
    site = _site(tmp_path, {'a/index.html': '<strong>a</strong>'})
    _scan(site)
    (site / sf._PAGES_REL).write_text('{"signature": "x", "pages": {"a/index.html": 7}', encoding='utf-8')
    chars, stats = _scan(site)
    assert chars == {'a'} and stats['scanned'] == 1
