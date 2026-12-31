"""scripts/ci/pick_deploy_runner.sh: Mac when idle, Linux otherwise, never fails."""

import json
import subprocess
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parent.parent / 'scripts/ci/pick_deploy_runner.sh'
MAC = '["self-hosted","macOS"]'
LINUX = '["self-hosted","Linux"]'


def runner(os_label, status='online', busy=False):
    return {'name': f'{os_label}-1', 'status': status, 'busy': busy,
            'labels': [{'name': 'self-hosted'}, {'name': os_label}]}


def pick(tmp_path, runners=None, requested='auto', token='t'):
    out = tmp_path / 'out'
    out.unlink(missing_ok=True)
    env = {'PATH': '/usr/bin:/bin:/opt/homebrew/bin:/usr/local/bin',
           'GITHUB_OUTPUT': str(out), 'REQUESTED': requested,
           'GH_TOKEN': token, 'REPO': 'o/r'}
    if runners is not None:
        env['RUNNERS_JSON'] = json.dumps({'runners': runners})
    result = subprocess.run(['bash', str(SCRIPT)], env=env, capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
    return out.read_text().strip().removeprefix('labels=')


@pytest.mark.parametrize('runners, want', [
    ([runner('macOS'), runner('Linux')], MAC),                          # idle Mac wins
    ([runner('macOS', busy=True), runner('Linux')], LINUX),             # busy Mac
    ([runner('macOS', status='offline'), runner('Linux')], LINUX),      # Mac off
    ([runner('Linux')], LINUX),                                         # no Mac registered
    ([runner('macOS', busy=True), runner('Linux', status='offline')], MAC),  # only Mac up
    ([], LINUX),                                                        # nothing online
])
def test_choice(tmp_path, runners, want):
    assert pick(tmp_path, runners) == want


def test_requested_runner_wins(tmp_path):
    assert pick(tmp_path, [runner('macOS')], requested='Linux') == LINUX
    assert pick(tmp_path, [runner('Linux')], requested='macOS') == MAC


def test_no_token_means_linux(tmp_path):
    assert pick(tmp_path, runners=None, token='') == LINUX


def test_garbage_api_response_means_linux(tmp_path):
    out = tmp_path / 'out'
    env = {'PATH': '/usr/bin:/bin:/opt/homebrew/bin:/usr/local/bin', 'GITHUB_OUTPUT': str(out),
           'GH_TOKEN': 't', 'REPO': 'o/r', 'RUNNERS_JSON': '<html>rate limited</html>'}
    subprocess.run(['bash', str(SCRIPT)], env=env, check=True, capture_output=True)
    assert out.read_text().strip() == f'labels={LINUX}'
