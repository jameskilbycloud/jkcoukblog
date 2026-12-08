from check_links import LABEL_RE, classify, registrable


def r(status=200, final=None, error=None):
    return {'status': status, 'final': final, 'error': error}


def test_registrable():
    assert registrable('www.zen.co.uk') == 'zen.co.uk'
    assert registrable('business.zen.co.uk') == 'zen.co.uk'
    assert registrable('docs.searxng.org') == 'searxng.org'


def test_broken():
    assert classify('https://a.com/x', r(404, 'https://a.com/x'), False, None) == 'broken'
    assert classify('https://a.com/x', r(None, None, 'ConnectionError'), False, None) == 'broken'


def test_bot_block_is_not_broken():
    assert classify('https://a.com/', r(403, 'https://a.com/'), False, None) == 'blocked'


def test_hijacked_domain_is_flagged_against_baseline():
    # veeamug.uk → gambling site, Dec 2026
    assert classify('https://veeamug.uk/', r(200, 'https://sao789.br.com/'), False, 'https://veeamug.uk/') == 'moved'
    assert classify('https://veeamug.uk/', r(200, 'https://veeamug.uk/'), False, 'https://veeamug.uk/') == 'ok'


def test_expected_shortener_hops_not_flagged_first_run():
    assert classify('https://amzn.to/abc', r(200, 'https://www.amazon.co.uk/dp/X'), False, None) == 'ok'
    assert classify('https://youtu.be/x', r(200, 'https://www.youtube.com/watch?v=x'), False, None) == 'ok'


def test_login_wall_unless_labelled():
    signin = 'https://access.broadcom.com/default/ui/v1/signin/'
    assert classify('https://knowledge.broadcom.com/a', r(200, signin), False, None) == 'login'
    assert classify('https://knowledge.broadcom.com/a', r(200, signin), True, None) == 'ok'


def test_label_detection():
    assert LABEL_RE.match(' (Broadcom login required)')
    assert LABEL_RE.match(' (login required) and more')
    assert not LABEL_RE.match(' and some text')
