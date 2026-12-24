#!/usr/bin/env python3
"""
Rewrite absolute https://<TARGET_DOMAIN>/ URLs in the built site to
root-relative ones, so the same build works on jameskilby.co.uk and on the
jkcoukblog.pages.dev preview host.

Runs once, from finalize_output.py, after validation (the validators expect
the absolute form a fresh build produces — see restore_seeded_urls.py).
Canonical, Open Graph/Twitter and JSON-LD URLs are left absolute.
"""
import re
import sys
from pathlib import Path
from config import Config

def convert_html_to_relative_urls(html_content):
    """Convert absolute URLs to relative URLs for staging.

    Preserves absolute URLs in elements that require them for correctness:
    - <meta property="og:*"> and <meta name="twitter:image"> (social previews)
    - <link rel="canonical"> (SEO deduplication)
    - <script type="application/ld+json"> blocks (structured data)
    """
    # Get domain from config
    target_domain = Config.TARGET_DOMAIN.replace('https://', '').replace('http://', '')

    # Protect elements that must keep absolute URLs by replacing them with
    # placeholders before the global regex runs, then restoring them after.
    preserved = []

    def _preserve(match):
        idx = len(preserved)
        preserved.append(match.group(0))
        return f'__PRESERVE_{idx}__'

    # Preserve canonical links
    html_content = re.sub(
        r'<link\s[^>]*rel=["\']canonical["\'][^>]*/?>',
        _preserve,
        html_content,
        flags=re.IGNORECASE,
    )

    # Preserve OG and Twitter meta tags with URL values
    html_content = re.sub(
        r'<meta\s[^>]*(?:property=["\']og:|name=["\']twitter:image)[^>]*/?>',
        _preserve,
        html_content,
        flags=re.IGNORECASE,
    )

    # Preserve JSON-LD script blocks
    html_content = re.sub(
        r'<script\s[^>]*type=["\']application/ld\+json["\'][^>]*>.*?</script>',
        _preserve,
        html_content,
        flags=re.IGNORECASE | re.DOTALL,
    )

    # Apply the domain-stripping replacements
    html_content = re.sub(
        rf'https://{re.escape(target_domain)}/wp-content/',
        '/wp-content/',
        html_content
    )

    html_content = re.sub(
        rf'https://{re.escape(target_domain)}/',
        '/',
        html_content
    )

    # Restore preserved elements
    for idx, original in enumerate(preserved):
        html_content = html_content.replace(f'__PRESERVE_{idx}__', original)

    return html_content

def convert_css_urls(css_content):
    """Convert WordPress URLs in CSS files to relative URLs"""
    # Get domains from config
    wp_domain = Config.WP_URL.replace('https://', '').replace('http://', '')
    target_domain = Config.TARGET_DOMAIN.replace('https://', '').replace('http://', '')
    
    # Replace WordPress private site font URLs with relative paths
    css_content = re.sub(
        rf'https://{re.escape(wp_domain)}/wp-content/',
        '/wp-content/',
        css_content
    )
    
    # Also replace any absolute references to the public domain in CSS
    css_content = re.sub(
        rf'https://{re.escape(target_domain)}/wp-content/',
        '/wp-content/',
        css_content
    )
    
    return css_content

def process_directory(directory):
    """Process all HTML and CSS files in directory"""
    html_files = list(Path(directory).rglob('*.html'))
    css_files = list(Path(directory).rglob('*.css'))
    
    print(f"🔄 Converting {len(html_files)} HTML files to use relative URLs...")
    
    for html_file in html_files:
        # Read original content
        original_content = html_file.read_text(encoding='utf-8')
        
        # Convert URLs
        converted_content = convert_html_to_relative_urls(original_content)
        
        # Write back if changed
        if original_content != converted_content:
            html_file.write_text(converted_content, encoding='utf-8')
            print(f"✅ Converted HTML: {html_file.relative_to(directory)}")
    
    print(f"🎨 Converting {len(css_files)} CSS files to use relative URLs...")
    
    for css_file in css_files:
        try:
            # Read original content
            original_content = css_file.read_text(encoding='utf-8')
            
            # Convert URLs
            converted_content = convert_css_urls(original_content)
            
            # Write back if changed
            if original_content != converted_content:
                css_file.write_text(converted_content, encoding='utf-8')
                print(f"✅ Converted CSS: {css_file.relative_to(directory)}")
        except Exception as e:
            print(f"⚠️  Error processing CSS {css_file.relative_to(directory)}: {e}")
    
    print("✅ Conversion complete!")

if __name__ == "__main__":
    site_dir = Path(sys.argv[1] if len(sys.argv) > 1 else "public")
    if not site_dir.is_dir():
        print(f"❌ {site_dir} not found!")
        sys.exit(1)

    process_directory(site_dir)
