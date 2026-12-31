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
