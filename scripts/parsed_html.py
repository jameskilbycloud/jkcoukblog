#!/usr/bin/env python3
"""
Parse each HTML file once per process.

The validators run several checks over every page, and each check used to
re-read and re-parse the page with BeautifulSoup. Parsing is about 90% of their
run time, and the self-hosted runner is slow, so parsing a 270-page site five
times cost tens of seconds per deploy. The checks only read the tree, so they
can share one parse.

    from parsed_html import parse_html_file
    soup = parse_html_file(path)      # cached: the same object every call

The cache keeps every parsed page for the life of the process (~150 MB for
the current site), which is fine for these short-lived scripts. Callers must
not modify the returned tree (no decompose/extract/insert); copy it first if
a check ever needs to. Read errors and decode errors are raised on every call
and never cached, so callers' existing error handling still applies.
"""

from functools import lru_cache
from pathlib import Path

from bs4 import BeautifulSoup


@lru_cache(maxsize=None)
def _parse(resolved: str) -> BeautifulSoup:
    with open(resolved, 'r', encoding='utf-8') as f:
        return BeautifulSoup(f.read(), 'html.parser')


def parse_html_file(path) -> BeautifulSoup:
    """BeautifulSoup tree of `path` (html.parser), parsed at most once."""
    return _parse(str(Path(path).resolve()))
