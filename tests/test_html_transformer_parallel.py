"""The transformer gives the same pages and counters in worker processes as serially."""

import shutil

from PIL import Image

import html_transformer
from html_transformer import HTMLTransformer, _worker_count

PAGE = """<!DOCTYPE html><html><head><meta charset="utf-8"><title>Post {i}</title>
<link rel="stylesheet" href="/assets/css/a.css"></head>
<body><main><article><h1>Post {i}</h1><p>Body text for page {i} with enough words to describe it.</p>
<img src="/wp-content/uploads/2024/01/pic{n}.jpg" width="800" height="600" alt="">
<img src="/wp-content/uploads/2024/01/missing{i}.jpg" width="10" height="10">
</article></main></body></html>"""


def _site(root):
    up = root / 'wp-content/uploads/2024/01'
    up.mkdir(parents=True)
    for n in range(3):
        img = Image.new('RGB', (800, 600), (n * 40, 90, 120))
        img.save(up / f'pic{n}.jpg')
        img.save(up / f'pic{n}.webp')
        img.save(up / f'pic{n}.avif')
    css = root / 'assets/css'
    css.mkdir(parents=True)
    (css / 'a.css').write_text('h1{color:red}p{margin:0}.unused{top:0}', encoding='utf-8')
    for i in range(30):
        page = root / f'2024/01/post-{i}/index.html'
        page.parent.mkdir(parents=True)
        page.write_text(PAGE.format(i=i, n=i % 3), encoding='utf-8')
    return root


def _run(site, monkeypatch, workers):
    monkeypatch.setenv('HTML_TRANSFORM_WORKERS', str(workers))
    t = HTMLTransformer(str(site))
    t._reset_counters()          # class-level picture-repair counters
    t.process_all_files()
    c = t._counters()
    c['files'] = (t.files_processed, t.files_modified)
    return c


def test_parallel_matches_serial(tmp_path, monkeypatch, capsys):
    serial = _site(tmp_path / 'serial')
    parallel = tmp_path / 'parallel'
    shutil.copytree(serial, parallel)

    a = _run(serial, monkeypatch, 1)
    b = _run(parallel, monkeypatch, 3)
    out = capsys.readouterr().out
    assert '30 files, 1 process\n' in out and '30 files, 3 processes' in out

    assert a == b
    assert a['files'] == (30, 30)
    assert a['pictures']['images_converted'] > 0          # the picture pass ran
    for page in serial.rglob('*.html'):
        assert page.read_bytes() == (parallel / page.relative_to(serial)).read_bytes(), page


def test_worker_count(monkeypatch):
    monkeypatch.setenv('HTML_TRANSFORM_WORKERS', '4')
    assert _worker_count(270) == 4
    assert _worker_count(25) == 2        # never more than one per ~10 pages
    assert _worker_count(5) == 1
    monkeypatch.setenv('HTML_TRANSFORM_WORKERS', '')
    monkeypatch.setattr(html_transformer.os, 'cpu_count', lambda: 32)
    assert _worker_count(270) == 8       # capped
