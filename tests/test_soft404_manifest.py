from generate_soft404_artefacts import collect_content_paths


def _page(root, rel):
    f = root / rel
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text('<html></html>')


def test_manifest_lists_every_page_on_disk(tmp_path):
    # make pages runs before make site-manifest, so changelog/stats are on
    # disk by the time the manifest is built, even on a full build.
    for rel in ('index.html', 'lab/index.html', 'stats/index.html',
                'changelog/index.html'):
        _page(tmp_path, rel)
    assert collect_content_paths(tmp_path) == ['/', '/changelog', '/lab', '/stats']


def test_404_body_is_not_a_content_path(tmp_path):
    # Seeded from the previous build, 404.html is on disk when the manifest
    # is built; listing it would make the Worker serve /404 with a 200.
    _page(tmp_path, 'index.html')
    _page(tmp_path, '404.html')
    assert collect_content_paths(tmp_path) == ['/']
