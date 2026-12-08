from generate_soft404_artefacts import LATE_GENERATED_PATHS, collect_content_paths


def test_late_generated_pages_in_manifest_on_a_full_build(tmp_path):
    # A full build: no seeded stats/changelog in the output yet.
    (tmp_path / 'index.html').write_text('<html></html>')
    (tmp_path / 'lab').mkdir()
    (tmp_path / 'lab' / 'index.html').write_text('<html></html>')
    paths = collect_content_paths(tmp_path)
    assert {'/', '/lab', '/stats', '/changelog'} <= set(paths)
    assert set(LATE_GENERATED_PATHS) == {'/stats', '/changelog'}
