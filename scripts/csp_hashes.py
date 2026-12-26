#!/usr/bin/env python3
"""Allow the site's own inline scripts by hash, so the CSP can refuse the rest.

The repo-root `_headers` CSP keeps `'unsafe-inline'` in script-src only as the
fallback for CSP Level 1 browsers: a browser that understands hashes ignores
`'unsafe-inline'` as soon as one hash is present. This step adds those hashes.

It reads every built HTML page, hashes each inline executable <script> (data
blocks such as JSON-LD are not scripts and need no hash) and each inline event
handler attribute (`onload="…"`, allowed through `'unsafe-hashes'`), and writes
the resulting policy into the built `_headers` and `_worker.js`, which must
both say the same thing.

It runs last, at the end of finalize_output.py: a hash is of the exact bytes a
page ships, so nothing may rewrite the HTML afterwards.

Usage:
    python3 scripts/csp_hashes.py ./static-output
"""

from __future__ import annotations

import base64
import hashlib
import json
import re
import sys
from html.parser import HTMLParser
from pathlib import Path

# Cloudflare Pages ignores a _headers line longer than this.
MAX_HEADER_LINE = 2000

# <script type> values a browser executes, or treats as script for CSP.
# Anything else (application/ld+json, application/json, text/template…) is a
# data block, which CSP doesn't govern.
EXECUTABLE_TYPES = {
    '', 'module', 'speculationrules',
    'text/javascript', 'application/javascript', 'application/ecmascript',
    'text/ecmascript', 'text/jscript', 'text/livescript',
}

CSP_LINE_RE = re.compile(r'^(?P<lead>\s*Content-Security-Policy:\s*)(?P<value>.+)$', re.M)
WORKER_CSP_RE = re.compile(
    r'(/\*__CSP_FROM_HEADERS_START__\*/)(.*?)(/\*__CSP_FROM_HEADERS_END__\*/)', re.S)


class CspError(RuntimeError):
    """The build can't be given a policy that keeps every page working."""


def csp_hash(text: str) -> str:
    """CSP source expression for this script or handler text."""
    digest = hashlib.sha256(text.encode('utf-8')).digest()
    return f"'sha256-{base64.b64encode(digest).decode()}'"


def _normalise_newlines(text: str) -> str:
    # The HTML parser turns CRLF and lone CR into LF before anything sees the
    # text, so the hash a browser computes is over LF-only text.
    return text.replace('\r\n', '\n').replace('\r', '\n')


class _InlineScripts(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=False)
        self.scripts: list[str] = []
        self.handlers: list[str] = []
        self.js_urls: list[str] = []
        self._in_script = False
        self._executable = False
        self._buf: list[str] = []

    def handle_starttag(self, tag, attrs):
        for name, value in attrs:
            if value is None:
                continue
            if name.startswith('on'):
                # HTMLParser has already decoded entities in attribute values,
                # as a browser does before hashing a handler.
                self.handlers.append(_normalise_newlines(value))
            elif name in ('href', 'src', 'action', 'formaction') and \
                    value.strip().lower().startswith('javascript:'):
                self.js_urls.append(value)
        if tag == 'script':
            attrs = dict(attrs)
            kind = (attrs.get('type') or '').strip().lower()
            self._in_script = True
            self._executable = 'src' not in attrs and kind in EXECUTABLE_TYPES
            self._buf = []

    def handle_data(self, data):
        if self._in_script:
            self._buf.append(data)

    def handle_endtag(self, tag):
        if tag == 'script' and self._in_script:
            if self._executable:
                self.scripts.append(_normalise_newlines(''.join(self._buf)))
            self._in_script = False


def collect(site_dir: Path) -> tuple[set[str], set[str], dict[str, str]]:
    """Script hashes, handler hashes, and one page per hash (for messages)."""
    scripts: set[str] = set()
    handlers: set[str] = set()
    where: dict[str, str] = {}
    bad_urls: list[str] = []
    for page in sorted(site_dir.rglob('*.html')):
        parser = _InlineScripts()
        parser.feed(page.read_text(encoding='utf-8', errors='replace'))
        parser.close()
        rel = page.relative_to(site_dir).as_posix()
        for body in parser.scripts:
            h = csp_hash(body)
            scripts.add(h)
            where.setdefault(h, rel)
        for value in parser.handlers:
            h = csp_hash(value)
            handlers.add(h)
            where.setdefault(h, rel)
        bad_urls += [f'{rel}: {u[:60]}' for u in parser.js_urls]
    if bad_urls:
        raise CspError('javascript: URLs can only run with script-src '
                       "'unsafe-inline'; use a listener instead:\n  " + '\n  '.join(bad_urls[:10]))
    return scripts, handlers, where


def with_hashes(policy: str, scripts: set[str], handlers: set[str]) -> str:
    """The policy with the hashes (and 'unsafe-hashes' for handlers) in script-src."""
    directives = [d.strip() for d in policy.split(';') if d.strip()]
    for i, directive in enumerate(directives):
        if directive.split()[0] == 'script-src':
            break
    else:
        raise CspError('the CSP has no script-src directive')
    sources = directive.split()[1:]
    sources = [s for s in sources if not s.startswith("'sha256-") and s != "'unsafe-hashes'"]
    if handlers:
        sources.append("'unsafe-hashes'")
    sources += sorted(scripts | handlers)
    directives[i] = ' '.join(['script-src'] + sources)
    return '; '.join(directives)


def stamp(site_dir: Path) -> str:
    """Write the hashed policy into the built _headers and _worker.js."""
    headers_file = site_dir / '_headers'
    worker_file = site_dir / '_worker.js'
    headers = headers_file.read_text(encoding='utf-8')
    # The first CSP line is the global `/*` block's; the others are `!` detaches.
    match = CSP_LINE_RE.search(headers)
    if not match:
        raise CspError(f'no Content-Security-Policy line in {headers_file}')

    scripts, handlers, where = collect(site_dir)
    policy = with_hashes(match.group('value').strip(), scripts, handlers)
    line = match.group('lead') + policy
    if len(line) > MAX_HEADER_LINE:
        raise CspError(
            f'the CSP line would be {len(line)} characters, over the '
            f'{MAX_HEADER_LINE} Cloudflare Pages reads. {len(scripts)} distinct inline '
            'scripts — move the large or per-page ones into a .js file. First seen on:\n  '
            + '\n  '.join(sorted(set(where.values()))[:15]))
    headers_file.write_text(headers[:match.start()] + line + headers[match.end():], encoding='utf-8')

    worker = worker_file.read_text(encoding='utf-8')
    if not WORKER_CSP_RE.search(worker):
        raise CspError(f'no CSP placeholder in {worker_file}')
    worker = WORKER_CSP_RE.sub(lambda m: m.group(1) + json.dumps(policy) + m.group(3), worker, count=1)
    worker_file.write_text(worker, encoding='utf-8')

    print(f'✅ CSP: {len(scripts)} inline script hash(es), {len(handlers)} handler hash(es) '
          f'in script-src ({len(line)}/{MAX_HEADER_LINE} characters)')
    return policy


def main(argv: list[str]) -> int:
    site_dir = Path(argv[1] if len(argv) > 1 else './static-output')
    try:
        stamp(site_dir)
    except CspError as e:
        print(f'❌ {e}', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv))

