"""generate_changelog reads `git log` records that span lines.

Regression: the log was split on newlines, so each body line became a fake
commit, and one containing '|' parsed with an empty date and crashed the
changelog step (deploy 51663657214).
"""
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'scripts'))

from generate_changelog import GIT_LOG_FORMAT, parse_git_log  # noqa: E402


def _git(repo, *args):
    return subprocess.run(['git', '-C', str(repo), *args], check=True,
                          capture_output=True, text=True).stdout


def test_multiline_bodies_with_pipes_parse_as_one_commit_each(tmp_path):
    _git(tmp_path, 'init', '-q')
    _git(tmp_path, 'config', 'user.email', 'test@example.com')
    _git(tmp_path, 'config', 'user.name', 'Test')
    _git(tmp_path, 'commit', '-q', '--allow-empty', '-m', 'feat: first')
    _git(tmp_path, 'commit', '-q', '--allow-empty', '-m',
         'refactor: second\n\n- `|| echo` hid failures\n- a | b | c\n\nmore')

    commits = list(parse_git_log(_git(tmp_path, 'log', f'--pretty=format:{GIT_LOG_FORMAT}')))

    assert [c[2] for c in commits] == ['refactor: second', 'feat: first']
    _hash, date, _subject, body = commits[0]
    assert date[:4].isdigit()
    assert body == '- `|| echo` hid failures\n- a | b | c\n\nmore'
    assert commits[1][3] == ''


def test_only_the_first_body_line_reaches_the_public_page(tmp_path, monkeypatch):
    import generate_changelog
    _git(tmp_path, 'init', '-q')
    _git(tmp_path, 'config', 'user.email', 'test@example.com')
    _git(tmp_path, 'config', 'user.name', 'Test')
    _git(tmp_path, 'commit', '-q', '--allow-empty', '-m',
         'fix: strip the theme credit\n\nshort summary\n\nit linked to kadencewp.com')
    monkeypatch.chdir(tmp_path)

    [change] = generate_changelog.get_recent_changes()

    assert change['body'] == 'short summary'
