import json

from bs4 import BeautifulSoup

from content_dates import (LEDGER_NAME, ContentDateLedger, is_substantive,
                           page_modified, paragraph_hashes)

WP_DATE = '2026-12-05T10:26:20+00:00'


def _page(paragraphs, modified=WP_DATE):
    body = ''.join(f'<p>{p}</p>' for p in paragraphs)
    ld = json.dumps({'@context': 'https://schema.org', '@graph': [
        {'@type': 'WebPage', '@id': '#webpage', 'dateModified': modified},
        {'@type': 'TechArticle', 'headline': 'x', 'dateModified': modified}]})
    return (f'<html><head><meta property="article:modified_time" content="{modified}">'
            f'<meta property="og:updated_time" content="{modified}">'
            f'<script type="application/ld+json">{ld}</script></head><body>'
            f'<time class="updated" datetime="{modified}">December 5, 2026</time>'
            f'<div class="entry-content">{body}</div>'
            f'<article class="loop-entry"><time class="updated" datetime="2020-01-01T00:00:00+00:00">x</time></article>'
            f'</body></html>')


PARAS = [f'Paragraph number {i} with some words.' for i in range(20)]


def _write(root, url, html):
    d = root / url.strip('/')
    d.mkdir(parents=True, exist_ok=True)
    (d / 'index.html').write_text(html)
    return d / 'index.html'


def _run(tmp_path, html, prev_pages=None, seed=None):
    out, prev = tmp_path / 'out', tmp_path / 'prev'
    prev.mkdir(exist_ok=True)
    if prev_pages is not None:
        (prev / LEDGER_NAME).write_text(json.dumps({'version': 1, 'pages': prev_pages}))
    seed_file = tmp_path / 'seed.json'
    seed_file.write_text(json.dumps(seed or {}))
    f = _write(out, '/2024/06/post/', html)
    ContentDateLedger(out, prev, seed_file).apply()
    ledger = json.loads((out / LEDGER_NAME).read_text())['pages']
    return BeautifulSoup(f.read_text(), 'html.parser'), ledger['/2024/06/post/']


class TestSubstantive:
    def test_typo_and_link_sweeps_are_not(self):
        new = list(PARAS)
        new[3] = new[3].replace('words', 'word')
        assert not is_substantive(PARAS, new)

    def test_new_section_is(self):
        assert is_substantive(PARAS, PARAS + ['New heading', 'New a.', 'New b.'])

    def test_link_markup_ignored(self):
        a = BeautifulSoup('<p>see <a href="/x">this</a></p>', 'html.parser')
        b = BeautifulSoup('<p>see <a href="/y" class="z">this</a></p>', 'html.parser')
        assert paragraph_hashes(a) == paragraph_hashes(b)


class TestLedger:
    OLD = '2026-07-11T07:47:13+00:00'

    def test_sweep_held_at_previous_date_everywhere(self, tmp_path):
        soup, entry = _run(tmp_path, _page(PARAS),
                           {'/2024/06/post/': {'date': self.OLD,
                                               'paras': paragraph_hashes(BeautifulSoup(_page(PARAS), 'html.parser').select_one('.entry-content'))}})
        assert entry['date'] == self.OLD
        assert page_modified(soup).isoformat() == self.OLD
        assert soup.find('meta', property='og:updated_time')['content'] == self.OLD
        own, card = soup.find_all('time', class_='updated')
        assert own['datetime'] == self.OLD and own.string == 'July 11, 2026'
        assert card['datetime'] == '2020-01-01T00:00:00+00:00'

    def test_substantive_edit_moves_date(self, tmp_path):
        old_paras = paragraph_hashes(BeautifulSoup(_page(PARAS[:15]), 'html.parser').select_one('.entry-content'))
        soup, entry = _run(tmp_path, _page(PARAS), {'/2024/06/post/': {'date': self.OLD, 'paras': old_paras}})
        assert entry['date'] == WP_DATE
        assert page_modified(soup).isoformat() == WP_DATE

    def test_drift_accumulates_against_stored_baseline(self, tmp_path):
        base = paragraph_hashes(BeautifulSoup(_page(PARAS), 'html.parser').select_one('.entry-content'))
        edited = list(PARAS)
        edited[0] += ' edit'
        _, entry = _run(tmp_path, _page(edited), {'/2024/06/post/': {'date': self.OLD, 'paras': base}})
        assert entry['date'] == self.OLD and entry['paras'] == base

    def test_new_url_uses_seed(self, tmp_path):
        _, entry = _run(tmp_path, _page(PARAS), None, {'/2024/06/post/': self.OLD})
        assert entry['date'] == self.OLD

    def test_new_url_without_seed_keeps_wp_date(self, tmp_path):
        soup, entry = _run(tmp_path, _page(PARAS))
        assert entry['date'] == WP_DATE
