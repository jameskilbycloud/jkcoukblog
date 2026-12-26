#!/usr/bin/env python3
"""
Generate Changelog Page

Automatically generates a changelog page with:
- Deployment statistics
- Lighthouse performance scores
- Git commit history
- Site improvements timeline
"""

import subprocess
import json
import os
from datetime import datetime
from html import escape as html_escape
from pathlib import Path

from build_stats import get_lighthouse_scores, get_git_stats
from config import Config
from site_fonts import font_face_css

TARGET_DOMAIN = Config.TARGET_DOMAIN.rstrip('/')
TARGET_HOST = TARGET_DOMAIN.split('://', 1)[-1]

HISTORY_REL = Path('changelog/lighthouse-history.json')


def load_lighthouse_history(output_dir=Path('public'), previous_dir=None):
    """Load historical Lighthouse scores.

    Read from the previously published site when given: a full rebuild does
    not seed the output directory, so reading only from there restarted the
    history from zero every weekly full deploy.
    """
    for base in (previous_dir, output_dir):
        if base is None:
            continue
        history_file = Path(base) / HISTORY_REL
        if not history_file.exists():
            continue
        try:
            with open(history_file, 'r') as f:
                return json.load(f)
        except (json.JSONDecodeError, OSError) as e:
            print(f"⚠️  Lighthouse history unreadable ({e}) — starting fresh")
            return []
    return []

SCORE_KEYS = ('performance', 'accessibility', 'best_practices', 'seo')


def _median(values):
    ordered = sorted(values)
    n = len(ordered)
    if not n:
        return None
    mid = n // 2
    return ordered[mid] if n % 2 else round((ordered[mid - 1] + ordered[mid]) / 2)


def save_lighthouse_scores(scores, history, output_dir=Path('public')):
    """Save current Lighthouse scores to history (one entry per date, median of
    that day's runs).

    One row per date is right for a 90-day trend, but "latest wins" made the
    row mean "whichever run happened to be last", which is not a property of
    the day at all. On 2026-08-09 the day recorded P73 — a single cold-cache
    outlier measured four minutes after a cache-purging deploy — while seven
    other runs that day scored 91-93. The trend then showed a cliff that
    nothing in the site had caused.

    Keeping every sample and reporting the median fixes both halves: the row
    resists a single bad run, and `samples` preserves the within-day detail
    that "latest wins" discarded. Consumers read date/performance/... off the
    entry as before and can ignore the extra keys.
    """
    today = datetime.now().strftime('%Y-%m-%d')

    sample = {'timestamp': scores['timestamp'],
              **{k: scores[k] for k in SCORE_KEYS}}

    prior = next((e for e in history if e.get('date') == today), None)
    samples = list(prior.get('samples', [])) if prior else []
    # Pre-existing rows predate `samples`; fold the old aggregate in as one
    # data point rather than discarding the day's history on upgrade.
    if prior and not samples:
        samples.append({'timestamp': prior.get('timestamp'),
                        **{k: prior[k] for k in SCORE_KEYS if k in prior}})
    # Every deploy re-reads the same data/lighthouse-latest.json until the
    # next Lighthouse run replaces it; count each measurement once.
    if not any(s.get('timestamp') == sample['timestamp'] for s in samples):
        samples.append(sample)

    entry = {
        'date': today,
        'timestamp': scores['timestamp'],
        'runs': len(samples),
        **{k: _median([s[k] for s in samples if k in s]) for k in SCORE_KEYS},
        'samples': samples,
    }

    history = [e for e in history if e.get('date') != today]
    history.append(entry)

    # Keep only the last 90 days of history
    cutoff_date = datetime.now().timestamp() - (90 * 24 * 60 * 60)
    history = [entry for entry in history if datetime.strptime(entry['date'], '%Y-%m-%d').timestamp() > cutoff_date]

    # Save to file
    history_file = Path(output_dir) / HISTORY_REL
    history_file.parent.mkdir(parents=True, exist_ok=True)
    with open(history_file, 'w') as f:
        json.dump(history, f, indent=2)

    print(f"✅ Saved Lighthouse scores to history ({len(history)} entries; "
          f"today P{entry['performance']} = median of {entry['runs']} run(s))")
    return history

def categorize_commit(subject, body):
    """Categorize a commit based on its message"""
    subject_lower = subject.lower()
    body_lower = body.lower()
    combined = subject_lower + ' ' + body_lower
    
    # Check for feature indicators
    feature_keywords = ['add', 'implement', 'create', 'new', 'feature', 'introduce']
    if any(keyword in subject_lower for keyword in feature_keywords):
        return 'feature'
    
    # Check for fix indicators
    fix_keywords = ['fix', 'resolve', 'correct', 'repair', 'patch', 'bug']
    if any(keyword in subject_lower for keyword in fix_keywords):
        return 'fix'
    
    # Check for documentation
    doc_keywords = ['doc', 'documentation', 'readme', 'comment']
    if any(keyword in combined for keyword in doc_keywords):
        return 'docs'
    
    # Check for improvements/refactoring
    improve_keywords = ['improve', 'enhance', 'optimize', 'refactor', 'update', 'upgrade', 'clean']
    if any(keyword in subject_lower for keyword in improve_keywords):
        return 'improvement'
    
    # Check for removal
    if 'remove' in subject_lower or 'delete' in subject_lower:
        return 'removal'
    
    # Default
    return 'other'

# Commits the CI pipelines make on main. They record build state, not changes
# to the site, so they don't belong in the public changelog.
PIPELINE_COMMIT_PREFIXES = (
    '🚀 Auto-update static site',            # pre-site-branch deploy commits
    'chore(build): update build caches',     # deploy-static-site.yml
    'chore(lighthouse): record scores',      # quality-checks.yml
)


def is_pipeline_commit(subject):
    return subject.startswith(PIPELINE_COMMIT_PREFIXES)


def get_recent_changes():
    """Get recent significant changes from git log with categorization"""
    print("📝 Extracting recent changes...")
    
    # Look back far enough that the 30 shown survive filtering out the
    # pipeline commits (Lighthouse alone records one most days).
    result = subprocess.run([
        'git', 'log', f'--pretty=format:{GIT_LOG_FORMAT}', '-200'
    ], capture_output=True, text=True)

    if result.returncode != 0:
        return []

    changes = []
    for commit_hash, date, subject, body in parse_git_log(result.stdout):
        if is_pipeline_commit(subject):
            continue
        # The page is public: show the subject and the first body line only,
        # as it always has. Full bodies carry internal detail (hostnames, file
        # paths, quoted markup) that validate_content_leaks.py rightly rejects.
        body = body.split('\n', 1)[0].strip()

        changes.append({
            'hash': commit_hash[:7],
            'date': datetime.fromisoformat(date.split()[0]).strftime('%Y-%m-%d'),
            'subject': subject,
            'body': body,
            'category': categorize_commit(subject, body),
        })

    return changes


# Unit separator between fields, record separator after each commit: commit
# bodies span lines and can contain any printable character (a body line with
# a '|' used to be parsed as a commit with an empty date and crash the build).
GIT_LOG_FORMAT = '%H%x1f%ci%x1f%s%x1f%b%x1e'


def parse_git_log(output):
    """(hash, date, subject, body) for each record GIT_LOG_FORMAT produced."""
    for record in output.split('\x1e'):
        fields = record.strip('\n').split('\x1f')
        if len(fields) == 4 and fields[0]:
            yield fields[0], fields[1], fields[2], fields[3].strip()


def generate_changelog_html(lighthouse_scores, git_stats, changes):
    """Generate the changelog HTML page"""
    print("🏗️  Generating changelog HTML...")
    
    html = f"""<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Changelog - James Kilby</title>
    <meta name="description" content="Site improvements, deployments, and performance metrics for James Kilby's technical blog.">
    <!--
        noindex,follow: /changelog/ is an auto-generated build artifact, not
        content meant to rank. Follow keeps internal-link discovery alive.
        Matches Config.NOINDEX_PATH_PATTERNS — this template runs AFTER
        html_transformer (which would also have injected this), so baking it
        in at source prevents the post-transform overwrite from undoing it.
    -->
    <meta name="robots" content="noindex, follow">
    <link rel="canonical" href="{TARGET_DOMAIN}/changelog/">
    <style>
        {font_face_css()}
        
        :root {{
            --bg-dark: #0a0a0a;
            --text-light: #fafafa;
            --accent-orange: #f6821f;
            --gray-mid: #404040;
            --gray-light: #666666;
        }}
        
        * {{
            margin: 0;
            padding: 0;
            box-sizing: border-box;
        }}
        
        body {{
            font-family: 'Space Grotesk', -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif;
            line-height: 1.6;
            color: var(--text-light);
            background: var(--bg-dark);
            padding: 20px;
            position: relative;
        }}
        
        body::before {{
            content: '';
            position: fixed;
            top: 0;
            left: 0;
            width: 100%;
            height: 100%;
            pointer-events: none;
            z-index: 0;
            opacity: 0.03;
            background-image: url("data:image/svg+xml,%3Csvg viewBox='0 0 400 400' xmlns='http://www.w3.org/2000/svg'%3E%3Cfilter id='noiseFilter'%3E%3CfeTurbulence type='fractalNoise' baseFrequency='3.5' numOctaves='4' stitchTiles='stitch'/%3E%3C/filter%3E%3Crect width='100%25' height='100%25' filter='url(%23noiseFilter)'/%3E%3C/svg%3E");
        }}
        
        .container {{
            max-width: 1200px;
            margin: 0 auto;
            background: rgba(255, 255, 255, 0.02);
            padding: 40px;
            border-radius: 0;
            border: 1px solid var(--gray-mid);
            position: relative;
            z-index: 1;
        }}
        
        h1 {{
            font-family: 'Anton', sans-serif;
            color: var(--text-light);
            margin-bottom: 10px;
            font-size: 2.5em;
            text-transform: uppercase;
            letter-spacing: 0.02em;
        }}
        
        h2 {{
            font-family: 'Anton', sans-serif;
            text-transform: uppercase;
            letter-spacing: 0.02em;
        }}
        
        .subtitle {{
            color: var(--gray-light);
            margin-bottom: 20px;
            font-size: 1.1em;
        }}

        .build-status {{
            margin-bottom: 30px;
            display: flex;
            gap: 10px;
            flex-wrap: wrap;
            align-items: center;
        }}

        .build-status a {{
            color: var(--accent-orange);
            text-decoration: none;
            font-weight: 600;
            text-transform: uppercase;
            letter-spacing: 0.05em;
            font-size: 0.8rem;
        }}

        .build-status a:hover,
        .build-status a:focus-visible {{
            text-decoration: underline;
        }}
        
        .metrics {{
            display: grid;
            grid-template-columns: repeat(auto-fit, minmax(250px, 1fr));
            gap: 20px;
            margin-bottom: 40px;
        }}
        
        .metric-card {{
            background: rgba(255, 255, 255, 0.02);
            padding: 20px;
            border-radius: 0;
            border: 1px solid var(--gray-mid);
            border-left: 4px solid var(--accent-orange);
        }}
        
        .metric-card h3 {{
            color: var(--gray-light);
            font-size: 0.9em;
            text-transform: uppercase;
            margin-bottom: 10px;
            font-weight: 600;
            letter-spacing: 0.05em;
        }}
        
        .metric-value {{
            font-size: 2em;
            font-weight: bold;
            color: var(--accent-orange);
        }}
        
        .metric-label {{
            color: var(--gray-light);
            font-size: 0.9em;
            margin-top: 5px;
        }}
        
        .lighthouse-scores {{
            display: grid;
            grid-template-columns: repeat(auto-fit, minmax(200px, 1fr));
            gap: 15px;
            margin-bottom: 40px;
        }}
        
        .score-card {{
            text-align: center;
            padding: 20px;
            background: rgba(255, 255, 255, 0.02);
            border-radius: 0;
            border: 1px solid var(--gray-mid);
        }}
        
        .score-circle {{
            width: 80px;
            height: 80px;
            border-radius: 50%;
            margin: 0 auto 15px;
            display: flex;
            align-items: center;
            justify-content: center;
            font-size: 1.5em;
            font-weight: bold;
            color: var(--bg-dark);
        }}
        
        .score-excellent {{ background: var(--accent-orange); }}
        .score-good {{ background: var(--gray-light); }}
        .score-poor {{ background: var(--gray-mid); }}
        
        .score-label {{
            color: var(--gray-light);
            font-weight: 600;
            font-size: 0.9em;
            text-transform: uppercase;
            letter-spacing: 0.05em;
        }}
        
        .changelog-section {{
            margin-top: 40px;
        }}
        
        .changelog-section h2 {{
            color: var(--text-light);
            margin-bottom: 20px;
            padding-bottom: 10px;
            border-bottom: 2px solid var(--gray-mid);
        }}
        
        .changelog-section p {{
            color: var(--gray-light);
        }}
        
        .change-entry {{
            margin-bottom: 30px;
            padding-left: 20px;
            border-left: 3px solid var(--gray-mid);
            transition: border-color 0.2s;
        }}
        
        .change-entry:hover {{
            border-left-color: var(--accent-orange);
        }}
        
        .change-date {{
            color: var(--accent-orange);
            font-weight: 600;
            margin-bottom: 5px;
        }}
        
        .change-title {{
            font-weight: 600;
            color: var(--text-light);
            margin-bottom: 10px;
            font-size: 1.1em;
        }}
        
        .change-details {{
            color: var(--gray-light);
            line-height: 1.6;
            white-space: pre-wrap;
        }}
        
        .change-hash {{
            display: inline-block;
            background: rgba(255, 255, 255, 0.05);
            padding: 2px 8px;
            border-radius: 0;
            border: 1px solid var(--gray-mid);
            font-family: 'JetBrains Mono', 'Courier New', monospace;
            font-size: 0.85em;
            color: var(--gray-light);
            margin-left: 10px;
        }}
        
        .category-badge {{
            display: inline-block;
            padding: 3px 10px;
            border-radius: 0;
            border: 1px solid var(--gray-mid);
            font-size: 0.75em;
            font-weight: 600;
            text-transform: uppercase;
            letter-spacing: 0.5px;
            margin-left: 10px;
        }}
        
        .badge-feature {{ background: rgba(246, 130, 31, 0.2); color: var(--accent-orange); border-color: var(--accent-orange); }}
        .badge-fix {{ background: rgba(255, 255, 255, 0.05); color: var(--gray-light); }}
        .badge-improvement {{ background: rgba(246, 130, 31, 0.1); color: var(--text-light); }}
        .badge-docs {{ background: rgba(255, 255, 255, 0.02); color: var(--gray-light); }}
        .badge-removal {{ background: rgba(255, 255, 255, 0.05); color: var(--gray-light); border-color: var(--gray-light); }}
        .badge-other {{ background: transparent; color: var(--gray-light); }}
        
        .back-link {{
            display: inline-block;
            color: var(--accent-orange);
            text-decoration: none;
            margin-bottom: 20px;
            font-weight: 600;
            text-transform: uppercase;
            letter-spacing: 0.05em;
            font-size: 0.9rem;
        }}
        
        .back-link:hover {{
            text-decoration: underline;
            opacity: 0.8;
        }}
        
        .timestamp {{
            text-align: right;
            color: var(--gray-light);
            font-size: 0.85em;
            margin-top: 40px;
            padding-top: 20px;
            border-top: 1px solid var(--gray-mid);
        }}
        
        @media (max-width: 768px) {{
            .container {{
                padding: 20px;
            }}
            
            h1 {{
                font-size: 2em;
            }}
            
            .metrics, .lighthouse-scores {{
                grid-template-columns: 1fr;
            }}
        }}
    </style>
    <script defer data-cfasync="false" data-domain="{TARGET_HOST}" src="/js/script.js"></script>
</head>
<body>
    <div class="container">
        <a href="/" class="back-link">← Back to Home</a>
        
        <h1>📋 Changelog</h1>
        <p class="subtitle">Site improvements, deployments, and performance metrics</p>

        <div class="build-status">
            <a href="https://github.com/{Config.GITHUB_REPO}/actions/workflows/quality-checks.yml"
               target="_blank" rel="noopener noreferrer"
               aria-label="View Quality Checks workflow on GitHub">Quality checks on GitHub →</a>
        </div>

        <div class="metrics">
            <div class="metric-card">
                <h3>Total Deployments</h3>
                <div class="metric-value">{git_stats['total_commits']}</div>
                <div class="metric-label">Git commits</div>
            </div>
            
            <div class="metric-card">
                <h3>Repository Age</h3>
                <div class="metric-value">{git_stats['age_days']}</div>
                <div class="metric-label">Days active</div>
            </div>
            
            <div class="metric-card">
                <h3>Contributors</h3>
                <div class="metric-value">{git_stats['contributors']}</div>
                <div class="metric-label">Active contributors</div>
            </div>
            
            <div class="metric-card">
                <h3>Last Deployment</h3>
                <div class="metric-value">{git_stats['last_deploy'].split()[0] if git_stats['last_deploy'] != 'N/A' else 'N/A'}</div>
                <div class="metric-label">{git_stats['last_deploy'].split()[1] if git_stats['last_deploy'] != 'N/A' and len(git_stats['last_deploy'].split()) > 1 else ''}</div>
            </div>
        </div>
        
        <h2>🚀 Lighthouse Performance Scores</h2>
        <p class="metric-label" style="margin-bottom: 15px;">Last checked: {lighthouse_scores['timestamp']}</p>
        
        <div class="lighthouse-scores">
            <div class="score-card">
                <div class="score-circle {'score-excellent' if lighthouse_scores['performance'] >= 90 else 'score-good' if lighthouse_scores['performance'] >= 50 else 'score-poor'}">
                    {lighthouse_scores['performance']}
                </div>
                <div class="score-label">Performance</div>
            </div>
            
            <div class="score-card">
                <div class="score-circle {'score-excellent' if lighthouse_scores['accessibility'] >= 90 else 'score-good' if lighthouse_scores['accessibility'] >= 50 else 'score-poor'}">
                    {lighthouse_scores['accessibility']}
                </div>
                <div class="score-label">Accessibility</div>
            </div>
            
            <div class="score-card">
                <div class="score-circle {'score-excellent' if lighthouse_scores['best_practices'] >= 90 else 'score-good' if lighthouse_scores['best_practices'] >= 50 else 'score-poor'}">
                    {lighthouse_scores['best_practices']}
                </div>
                <div class="score-label">Best Practices</div>
            </div>
            
            <div class="score-card">
                <div class="score-circle {'score-excellent' if lighthouse_scores['seo'] >= 90 else 'score-good' if lighthouse_scores['seo'] >= 50 else 'score-poor'}">
                    {lighthouse_scores['seo']}
                </div>
                <div class="score-label">SEO</div>
            </div>
        </div>
        
        <div class="changelog-section">
            <h2>Recent Changes</h2>
"""
    
    # Group changes by date
    current_date = None
    for change in changes[:30]:  # Show last 30 significant changes
        if change['date'] != current_date:
            if current_date is not None:
                html += "            <br>\n"
            current_date = change['date']
        
        # Clean up the subject and body, and HTML-escape to prevent
        # commit messages containing <tags> from being parsed as real elements
        subject = change['subject'].replace('Co-Authored-By: Warp <agent@warp.dev>', '').strip()
        subject = html_escape(subject)
        body = change['body'].replace('Co-Authored-By: Warp <agent@warp.dev>', '').strip()
        body = html_escape(body)
        
        # Get category badge
        category = change.get('category', 'other')
        category_label = category.replace('_', ' ').title()
        
        html += f"""
            <div class="change-entry">
                <div class="change-date">{change['date']} <span class="change-hash">{change['hash']}</span><span class="category-badge badge-{category}">{category_label}</span></div>
                <div class="change-title">{subject}</div>
"""
        
        if body and len(body) > 0:
            # Format body - show first paragraph or bullet points
            body_lines = [line.strip() for line in body.split('\n') if line.strip() and 'Co-Authored-By' not in line]
            if body_lines:
                html += f"""                <div class="change-details">{chr(10).join(body_lines[:5])}</div>\n"""
        
        html += "            </div>\n"
    
    html += f"""
        </div>
        
        <div class="timestamp">
            Page generated: {datetime.now().strftime('%Y-%m-%d %H:%M:%S UTC')}<br>
            Changelog powered by Git history and Lighthouse CI
        </div>
    </div>
</body>
</html>
"""
    
    return html

def main(argv=None):
    """Main function to generate changelog"""
    import argparse
    parser = argparse.ArgumentParser(description='Generate the /changelog/ page.')
    parser.add_argument('output_dir', nargs='?', default='public',
                        help='Built site directory to write changelog/ into')
    parser.add_argument('--previous', default=None,
                        help='Previously published site, read for Lighthouse history')
    args = parser.parse_args(argv)
    output_root = Path(args.output_dir)

    print("=" * 60)
    print("📋 Generating Changelog Page")
    print("=" * 60)
    
    # Gather data
    real_scores = get_lighthouse_scores()
    git_stats = get_git_stats()
    changes = get_recent_changes()

    # Load history; record the new measurement only when we actually have one.
    history = load_lighthouse_history(output_root, args.previous)
    if real_scores:
        history = save_lighthouse_scores(real_scores, history, output_root)

    # Choose what to render: the fresh measurement if present, else the most
    # recent real entry already in history, else a clearly-labelled placeholder
    # so the page still renders on a brand-new repo (before the first run).
    if real_scores:
        lighthouse_scores = real_scores
    elif history:
        lighthouse_scores = history[-1]
        print(f"ℹ️  No new measurement — rendering last recorded scores from {lighthouse_scores.get('date', 'unknown')}")
    else:
        print("ℹ️  No Lighthouse data available yet — rendering placeholder scores")
        lighthouse_scores = {
            'performance': 0, 'accessibility': 0, 'best_practices': 0, 'seo': 0,
            'timestamp': 'No measurement yet'
        }

    # Generate HTML
    html = generate_changelog_html(lighthouse_scores, git_stats, changes)
    
    # Write to file
    output_dir = output_root / 'changelog'
    output_dir.mkdir(parents=True, exist_ok=True)
    
    output_file = output_dir / 'index.html'
    output_file.write_text(html, encoding='utf-8')
    
    # Count changes by category
    category_counts = {}
    for change in changes:
        cat = change.get('category', 'other')
        category_counts[cat] = category_counts.get(cat, 0) + 1
    
    print("\n✅ Changelog generated successfully!")
    print(f"   📄 Output: {output_file}")
    print(f"   🌐 URL: {TARGET_DOMAIN}/changelog/")
    print(f"   📊 Lighthouse Performance: {lighthouse_scores['performance']}/100")
    print(f"   📈 Total Commits: {git_stats['total_commits']}")
    print(f"   📝 Recent Changes: {len(changes)}")
    print(f"   🏷️  Categories: {', '.join(f'{cat.title()}: {count}' for cat, count in sorted(category_counts.items()))}")
    print(f"   📅 Lighthouse History: {len(history)} entries")
    
    return True

if __name__ == '__main__':
    main()
