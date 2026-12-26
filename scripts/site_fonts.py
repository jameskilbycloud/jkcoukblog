"""The self-hosted @font-face rules, for pages that don't load the theme CSS.

brutalist-theme.css declares them; the standalone pages (changelog, stats)
inline the same rules rather than loading a third-party font CSS, which the
CSP's style-src blocks anyway.
"""

from pathlib import Path

THEME_CSS = Path(__file__).resolve().parent / 'brutalist-theme.css'


def font_face_css(theme_css: Path = THEME_CSS) -> str:
    """Every top-level @font-face rule in the theme stylesheet, one per line."""
    rules = [line.strip() for line in theme_css.read_text(encoding='utf-8').splitlines()
             if line.startswith('@font-face')]
    if not rules:
        raise RuntimeError(f'no @font-face rules found in {theme_css}')
    return '\n'.join(rules)
