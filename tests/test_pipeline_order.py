"""Pin the build order shared by the Makefile and the deploy workflow.

Several bugs came from steps running in the wrong order and nothing
noticing:

- internal_links.py injected <p class="internal-related-link"> after
  optimize_css.py had already pruned that rule as unused, so the asides
  shipped unstyled.
- /changelog/ and /stats/ were generated after validation, compression and
  the path manifest: never validated, compressed by a second pass, and
  absent from the manifest on a fresh build.
- The relative-URL rewrite ran after compression, which forced a second
  compression pass over every HTML file.

The workflow calls Makefile targets, so these tests check both: the
Makefile's `optimize` prerequisites are in dependency order, and the
workflow runs the same targets in the same order.
"""

import re
from pathlib import Path

import pytest

yaml = pytest.importorskip('yaml')

REPO_ROOT = Path(__file__).resolve().parent.parent
MAKEFILE = (REPO_ROOT / 'Makefile').read_text()
DEPLOY = yaml.safe_load((REPO_ROOT / '.github/workflows/deploy-static-site.yml').read_text())
STEPS = DEPLOY['jobs']['build-and-deploy']['steps']


def _prereqs(target):
    m = re.search(rf'^{re.escape(target)}:([^#\n]*)', MAKEFILE, re.M)
    assert m, f'no `{target}` target in the Makefile'
    return m.group(1).split()


def _step_index(predicate, what):
    for i, step in enumerate(STEPS):
        if predicate(step):
            return i
    raise AssertionError(f'no workflow step for: {what}')


def _make_step(target):
    """Index of the workflow step that runs `make <target>`."""
    pattern = re.compile(rf'\bmake\b[^\n]*?\b{re.escape(target)}\b')
    return _step_index(lambda s: bool(pattern.search(s.get('run', ''))), f'make {target}')


def _named(prefix):
    return _step_index(lambda s: str(s.get('name', '')).startswith(prefix), prefix)


OPTIMIZE_ORDER = [
    'optimize-images', 'internal-links', 'optimize-css', 'optimize-html',
    'pages', 'og-images', 'site-manifest', 'subset-fonts', 'minify-js',
    'prune-assets',
]


def test_makefile_build_runs_the_stages_in_order():
    assert _prereqs('build') == ['validate-source', 'generate', 'optimize', 'validate', 'finalize']


def test_makefile_optimize_order():
    assert _prereqs('optimize') == OPTIMIZE_ORDER


@pytest.mark.parametrize('before,after', [
    ('internal-links', 'optimize-css'),   # injected class must exist when CSS is pruned
    ('optimize-css', 'optimize-html'),    # critical CSS is extracted from pruned sheets
    ('optimize-html', 'pages'),           # self-contained pages bypass the transformer
    ('pages', 'site-manifest'),           # manifest must list /changelog/, /stats/
    ('pages', 'subset-fonts'),            # their glyphs must survive subsetting
    ('optimize-html', 'og-images'),       # OG cards need the final titles
    ('optimize-html', 'prune-assets'),    # sheets it inlines become unused
    ('pages', 'prune-assets'),            # self-contained pages may link sheets
])
def test_dependency_pairs(before, after):
    assert OPTIMIZE_ORDER.index(before) < OPTIMIZE_ORDER.index(after)


def test_workflow_runs_optimize_targets_in_makefile_order():
    image_step = _named('Optimize images')
    indices = [image_step] + [_make_step(t) for t in OPTIMIZE_ORDER[1:]]
    assert indices == sorted(indices), (
        'workflow optimisation steps are out of Makefile order: '
        + ', '.join(f'{t}@{i}' for t, i in zip(OPTIMIZE_ORDER, indices))
    )


def test_generate_then_derived_then_optimise():
    assert _named('Generate static site') < _make_step('derived') < _named('Optimize images')


def test_media_is_pruned_after_derived_and_before_images():
    # derived output can reference uploads; encoding a file about to be
    # deleted is wasted work.
    assert _prereqs('generate') == ['generate-site', 'derived', 'prune-media']
    assert _make_step('derived') < _make_step('prune-media') < _named('Optimize images')


def test_validation_runs_after_every_build_step_and_before_finalize():
    last_build = _make_step('prune-assets')
    validation = _named('Validate HTML, deployment, SEO')
    smoke = _named('Interactive UI smoke tests')
    finalize = _make_step('finalize')
    assert last_build < smoke < validation < finalize


def test_finalize_is_the_last_write_before_publishing():
    finalize = _make_step('finalize')
    move = _named('Move the build into public/')
    publish = _named('Commit and push static site')
    assert finalize < move < publish
    # Nothing between finalize and the publish step may touch the output.
    for step in STEPS[finalize + 1:move]:
        assert 'static-output' not in step.get('run', ''), step.get('name')


def test_no_precompression_stage():
    """Cloudflare Pages serves its own on-the-fly compression and never the
    .br/.gz sidecars (they were only downloadable as separate files —
    including _worker.js.br). Nothing should produce them again."""
    workflow_text = (REPO_ROOT / '.github/workflows/deploy-static-site.yml').read_text()
    assert 'brotli_compress' not in workflow_text
    assert 'brotli_compress' not in MAKEFILE
    assert not (REPO_ROOT / 'scripts' / 'brotli_compress.py').exists()


def test_post_deploy_steps_wait_for_pages():
    wait = _named('Wait for the Cloudflare Pages deployment')
    for name in ('Upload search index', 'Purge changed HTML', 'Purge static assets',
                 'Purge deleted files', 'Submit changed pages to IndexNow'):
        assert wait < _named(name), f'{name} must run after the Pages deployment is live'


def test_incremental_cache_saved_only_after_publish():
    save = _step_index(
        lambda s: s.get('with', {}).get('path') == '.build-cache.json'
        and 'cache/save@' in s.get('uses', ''),
        'incremental cache save',
    )
    assert _named('Commit and push static site') < save


def test_every_continue_on_error_step_is_reported():
    """A continue-on-error step missing from the report fails invisibly."""
    report = next(s for s in STEPS if s.get('id') == 'nonblocking_report')['run']
    for step in STEPS:
        if step.get('continue-on-error') and step.get('id'):
            assert f"steps.{step['id']}.outcome" in report, (
                f"{step['name']!r} is continue-on-error but not in the non-blocking report"
            )
