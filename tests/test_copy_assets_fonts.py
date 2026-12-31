"""copy_assets keeps seeded font subsets so subset_fonts' cache can hit."""

from pathlib import Path

import site_artifacts_builder
from site_artifacts_builder import SiteArtifactsBuilder
from subset_fonts import FONT_SPECS

ASSETS = Path(site_artifacts_builder.__file__).parent / 'assets'
MASTERS = ASSETS / 'fonts'


def test_fresh_build_gets_the_masters(tmp_path):
    SiteArtifactsBuilder(tmp_path, 'https://example.test').copy_assets()
    for spec in FONT_SPECS:
        name = spec.target_rel.rsplit('/', 1)[1]
        assert (tmp_path / spec.target_rel).read_bytes() == (MASTERS / name).read_bytes()


def test_seeded_subsets_are_not_overwritten(tmp_path):
    fonts = tmp_path / 'assets' / 'fonts'
    fonts.mkdir(parents=True)
    seeded = fonts / FONT_SPECS[0].target_rel.rsplit('/', 1)[1]
    seeded.write_bytes(b'subset from the previous site')
    SiteArtifactsBuilder(tmp_path, 'https://example.test').copy_assets()
    assert seeded.read_bytes() == b'subset from the previous site'
    # Everything else under assets/ is still copied (and refreshed).
    assert (fonts / FONT_SPECS[1].target_rel.rsplit('/', 1)[1]).stat().st_size > 1000
    for src in ASSETS.rglob('*'):
        if src.is_file() and src.suffix != '.woff2':
            assert (tmp_path / 'assets' / src.relative_to(ASSETS)).is_file(), src
