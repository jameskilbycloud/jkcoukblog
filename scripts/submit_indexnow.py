#!/usr/bin/env python3
"""
IndexNow Submission Script
Submits pages to search engines via the IndexNow protocol
https://www.indexnow.org/

The deploy passes --only with the HTML files that changed in the published
commit: IndexNow is for telling engines what changed, and resubmitting every
URL on every deploy is the pattern its docs ask senders to avoid. Without
--only, every indexable page is submitted (manual/bootstrap use). The key
file itself is published by finalize_output.py as part of the build.

Usage:
    python3 submit_indexnow.py public [--only changed-html.txt]
"""

import argparse
import re
import sys
import json
import requests
import uuid
from pathlib import Path
from datetime import datetime, timezone

from config import Config

class IndexNowSubmitter:
    """Submit URLs to search engines using IndexNow protocol"""
    
    # IndexNow endpoint (can be any participating search engine)
    INDEXNOW_ENDPOINTS = [
        'https://yandex.com/indexnow',         # Yandex — open spec, works without extra verification
        'https://api.indexnow.org/indexnow',  # Microsoft/Bing general endpoint (requires Bing Webmaster Tools verification)
        'https://www.bing.com/indexnow',      # Bing direct (same requirement as above)
    ]
    
    def __init__(self, site_domain, output_dir, key_location=None):
        """
        Initialize IndexNow submitter
        
        Args:
            site_domain: Your site domain (e.g., https://jameskilby.co.uk)
            output_dir: Directory containing the static site
            key_location: Optional path to store/read the API key
        """
        self.site_domain = site_domain.rstrip('/')
        self.output_dir = Path(output_dir)
        self.key_location = Path(key_location) if key_location else self.output_dir.parent / '.indexnow_key'
        
        # Get or generate API key
        self.api_key = self._get_or_create_key()
    
    def _get_or_create_key(self):
        """Get existing IndexNow key or create a new one"""
        if self.key_location.exists():
            key = self.key_location.read_text().strip()
            print(f"📋 Using existing IndexNow key from {self.key_location}")
            return key
        else:
            # Generate a new UUID-based key
            key = str(uuid.uuid4())
            self.key_location.write_text(key)
            print(f"🔑 Generated new IndexNow key: {key}")
            print(f"   Saved to: {self.key_location}")
            return key
    
    @staticmethod
    def _url_path(relative_path):
        """/a/b/ for a/b/index.html; None for pages that are not URLs to
        announce (the 404 body, any other non-index .html file)."""
        if relative_path.name != 'index.html':
            return None
        if relative_path.parent == Path('.'):
            return '/'
        return f'/{relative_path.parent.as_posix()}/'

    @staticmethod
    def _is_indexable(url_path, html_file):
        if any(re.match(p, url_path) for p in Config.NOINDEX_PATH_PATTERNS):
            return False
        try:
            head = html_file.read_text(encoding='utf-8', errors='replace')[:20000]
        except OSError:
            return False
        return not re.search(r'<meta[^>]+name=["\']robots["\'][^>]*noindex', head, re.I)

    def collect_urls(self, only=None):
        """Indexable page URLs in the built site, or only the given files
        (paths relative to output_dir, or with a leading public/)."""
        if only is None:
            html_files = list(self.output_dir.rglob('*.html'))
        else:
            html_files = []
            for rel in only:
                rel = rel.strip()
                if rel.startswith('public/'):
                    rel = rel[len('public/'):]
                if rel.endswith('.html') and (self.output_dir / rel).is_file():
                    html_files.append(self.output_dir / rel)

        urls = set()
        for html_file in html_files:
            url_path = self._url_path(html_file.relative_to(self.output_dir))
            if url_path and self._is_indexable(url_path, html_file):
                urls.add(f'{self.site_domain}{url_path}')

        urls = sorted(urls)
        print(f"📊 Collected {len(urls)} URLs to submit")
        return urls

    def submit_urls(self, urls, batch_size=10000):
        """
        Submit URLs to IndexNow
        
        Args:
            urls: List of URLs to submit
            batch_size: Maximum URLs per request (IndexNow limit is 10,000)
        
        Returns:
            Dict with submission results
        """
        if not urls:
            print("⚠️  No URLs to submit")
            return {'success': False, 'message': 'No URLs provided'}
        
        print(f"\n🚀 Submitting {len(urls)} URLs to IndexNow...")
        
        # Split into batches if needed
        batches = [urls[i:i + batch_size] for i in range(0, len(urls), batch_size)]
        
        results = {
            'total_urls': len(urls),
            'batches': len(batches),
            'successful_batches': 0,
            'failed_batches': 0,
            'responses': []
        }
        
        for batch_idx, batch in enumerate(batches, 1):
            print(f"\n📤 Submitting batch {batch_idx}/{len(batches)} ({len(batch)} URLs)...")
            
            # Prepare payload
            payload = {
                'host': self.site_domain.replace('https://', '').replace('http://', ''),
                'key': self.api_key,
                'keyLocation': f'{self.site_domain}/{self.api_key}.txt',
                'urlList': batch
            }
            
            # Try each endpoint until one succeeds
            success = False
            for endpoint in self.INDEXNOW_ENDPOINTS:
                try:
                    response = requests.post(
                        endpoint,
                        json=payload,
                        headers={
                            'Content-Type': 'application/json; charset=utf-8',
                            'User-Agent': 'IndexNowSubmitter/1.0'
                        },
                        timeout=30
                    )
                    
                    result = {
                        'batch': batch_idx,
                        'endpoint': endpoint,
                        'status_code': response.status_code,
                        'success': False
                    }
                    
                    # IndexNow returns 200 for success, 202 for accepted
                    if response.status_code in [200, 202]:
                        result['success'] = True
                        success = True
                        results['successful_batches'] += 1
                        print(f"   ✅ Success! Status {response.status_code} from {endpoint}")
                        print(f"      Submitted {len(batch)} URLs")
                    else:
                        result['message'] = response.text[:200] if response.text else 'No response body'
                        print(f"   ⚠️  Status {response.status_code} from {endpoint}")
                        if response.text:
                            print(f"      Response: {response.text[:200]}")
                    
                    results['responses'].append(result)
                    
                    # If successful, don't try other endpoints
                    if success:
                        break
                        
                except requests.exceptions.Timeout:
                    print(f"   ⏱️  Timeout for {endpoint}")
                    results['responses'].append({
                        'batch': batch_idx,
                        'endpoint': endpoint,
                        'success': False,
                        'message': 'Timeout'
                    })
                except requests.exceptions.RequestException as e:
                    print(f"   ❌ Error with {endpoint}: {str(e)[:100]}")
                    results['responses'].append({
                        'batch': batch_idx,
                        'endpoint': endpoint,
                        'success': False,
                        'message': str(e)[:200]
                    })
            
            if not success:
                results['failed_batches'] += 1
                print(f"   ❌ All endpoints failed for batch {batch_idx}")
        
        return results
    
    def save_submission_log(self, results, log_file='indexnow-submission.json'):
        """Save submission results to a log file"""
        log_path = self.output_dir.parent / log_file
        
        log_entry = {
            'timestamp': datetime.now(timezone.utc).isoformat().replace('+00:00', 'Z'),
            'site_domain': self.site_domain,
            'results': results
        }
        
        # Append to existing log or create new one
        if log_path.exists():
            try:
                with open(log_path, 'r') as f:
                    log_data = json.load(f)
                if not isinstance(log_data, list):
                    log_data = [log_data]
            except (json.JSONDecodeError, ValueError, IOError):
                log_data = []
        else:
            log_data = []
        
        log_data.append(log_entry)
        
        # Keep only last 30 submissions
        log_data = log_data[-30:]
        
        with open(log_path, 'w') as f:
            json.dump(log_data, f, indent=2)
        
        print(f"\n📝 Submission log saved to: {log_path}")
    
    def submit_all(self, only=None):
        """Complete IndexNow submission workflow"""
        print("=" * 60)
        print("🔔 IndexNow URL Submission")
        print("=" * 60)
        print(f"Site: {self.site_domain}")
        print(f"Output: {self.output_dir}")
        print(f"Key: {self.api_key[:8]}...{self.api_key[-4:]}")
        print("=" * 60)
        
        urls = self.collect_urls(only)

        if not urls:
            print("ℹ️  No indexable URLs changed — nothing to submit")
            return True
        
        # Submit to IndexNow
        results = self.submit_urls(urls)
        
        # Save log
        self.save_submission_log(results)
        
        # Print summary
        print("\n" + "=" * 60)
        print("📊 SUBMISSION SUMMARY")
        print("=" * 60)
        print(f"Total URLs: {results['total_urls']}")
        print(f"Batches: {results['batches']}")
        print(f"✅ Successful: {results['successful_batches']}")
        print(f"❌ Failed: {results['failed_batches']}")
        
        if results['successful_batches'] > 0:
            print("\n✅ IndexNow submission completed successfully!")
            print(f"   Search engines will be notified about {results['total_urls']} URLs")
            print(f"\n💡 Make sure {self.api_key}.txt is accessible at:")
            print(f"   {self.site_domain}/{self.api_key}.txt")
            return True
        else:
            print("\n❌ IndexNow submission failed!")
            print("   Please check the error messages above")
            return False

def main():
    parser = argparse.ArgumentParser(description='Submit pages to IndexNow.')
    parser.add_argument('output_dir', help='Built site directory (e.g. public)')
    parser.add_argument('--only', metavar='FILE',
                        help='File listing the changed HTML files to submit, one per line')
    args = parser.parse_args()

    only = None
    if args.only:
        only = Path(args.only).read_text(encoding='utf-8').splitlines()

    submitter = IndexNowSubmitter(
        site_domain=Config.TARGET_DOMAIN,
        output_dir=args.output_dir,
    )
    sys.exit(0 if submitter.submit_all(only) else 1)

if __name__ == "__main__":
    main()
