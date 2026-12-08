import json

import pytest

from stamp_worker_manifest import load_redirects

LIVE = ['/', '/vmc', '/2024/06/unifi-dhcp-option-43', '/stats']


def _file(tmp_path, redirects):
    f = tmp_path / 'redirects.json'
    f.write_text(json.dumps({'redirects': redirects}))
    return f


def test_valid_entries_normalised(tmp_path):
    out = load_redirects(LIVE, _file(tmp_path, {'/vmc/rest/': '/vmc', '/old-dhcp': '/2024/06/unifi-dhcp-option-43/'}))
    assert out == {'/vmc/rest': '/vmc/', '/old-dhcp': '/2024/06/unifi-dhcp-option-43/'}


@pytest.mark.parametrize('redirects, message', [
    ({'/vmc/': '/'}, 'live page'),
    ({'/gone': '/missing/'}, 'not a live page'),
    ({'/a': '/vmc/', '/vmc/x': '/a/'}, 'not a live page'),
    ({'gone': '/vmc/'}, 'must start with /'),
])
def test_bad_entries_rejected(tmp_path, redirects, message):
    with pytest.raises(ValueError, match=message):
        load_redirects(LIVE, _file(tmp_path, redirects))


def test_missing_file_is_empty(tmp_path):
    assert load_redirects(LIVE, tmp_path / 'nope.json') == {}
