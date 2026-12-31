"""content_validator.py's broken-link check must ignore #fragments and ?queries.

It looked for a file named after the whole href, so /lab/#apple-mac-mini-m1
was "broken" (there is no lab/#apple-mac-mini-m1), and every deploy's
content quality report failed on links to a section of another page.
"""

from bs4 import BeautifulSoup

from content_validator import ContentValidator


def _broken(tmp_path, hrefs):
    (tmp_path / 'lab').mkdir()
    (tmp_path / 'lab' / 'index.html').write_text('<h2 id="storage">Storage</h2>')
    (tmp_path / 'feed.xml').write_text('<rss/>')
    v = ContentValidator(tmp_path)
    html = ''.join(f'<a href="{h}">x</a>' for h in hrefs)
    v._check_broken_links(BeautifulSoup(html, 'html.parser'), tmp_path / 'page.html')
    return [e['link'] for e in v.errors]


def test_links_to_a_section_of_another_page_are_not_broken(tmp_path):
    assert _broken(tmp_path, ['/lab/#storage', '/lab/?ref=x', '/lab/?ref=x#storage',
                              '/lab#storage', '/feed.xml#top']) == []


def test_missing_pages_are_still_reported(tmp_path):
    assert _broken(tmp_path, ['/nope/#storage', '/nope/']) == ['/nope/#storage', '/nope/']


def test_protocol_relative_links_are_external(tmp_path):
    assert _broken(tmp_path, ['//example.com/x/']) == []


def test_percent_encoded_paths_are_decoded(tmp_path):
    (tmp_path / 'a b').mkdir()
    (tmp_path / 'a b' / 'index.html').write_text('')
    assert _broken(tmp_path, ['/a%20b/']) == []
