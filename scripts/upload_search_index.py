#!/usr/bin/env python3
"""Upload the built search index to Workers KV (SEARCH_INDEX namespace, key
"current"), where workers/search-api.js reads it.

Talks to the Cloudflare API directly (cf_kv_client.py): no Node or Wrangler
on the runner just for one KV write.

Environment:
    CLOUDFLARE_API_TOKEN, CLOUDFLARE_ACCOUNT_ID, KV_SEARCH_INDEX_ID

Exit codes: 0 uploaded, or skipped because a variable or the index is
missing (both reported); 1 the upload failed.

Usage:
    python3 scripts/upload_search_index.py public/search-index.json
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

from cf_kv_client import put_value

KEY = 'current'
REQUIRED_ENV = ('CLOUDFLARE_API_TOKEN', 'CLOUDFLARE_ACCOUNT_ID', 'KV_SEARCH_INDEX_ID')


def main(argv: list[str]) -> int:
    index = Path(argv[1] if len(argv) > 1 else 'public/search-index.json')
    if not index.is_file():
        print(f'⚠️  {index} not found — skipping search index upload')
        return 0
    missing = [name for name in REQUIRED_ENV if not os.environ.get(name)]
    if missing:
        print(f'ℹ️  Skipping search index upload ({", ".join(missing)} not set)')
        return 0

    data = index.read_bytes()
    put_value(
        os.environ['CLOUDFLARE_API_TOKEN'],
        os.environ['CLOUDFLARE_ACCOUNT_ID'],
        os.environ['KV_SEARCH_INDEX_ID'],
        KEY,
        data,
    )
    print(f'✅ Search index uploaded to KV ({len(data) / 1024:.0f} KB, key "{KEY}")')
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv))
