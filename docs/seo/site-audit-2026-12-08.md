# SEO vs analytics review: jameskilby.co.uk (2026-12-08)

This follows `site-audit-2026-11-12.md`. It compares **Google Search Console** with **Plausible**. No post content was changed. The code fixes are in PR #259.

**How this was checked**
- **GSC API** (`sc-domain:jameskilby.co.uk`):
  - URL Inspection of all 83 sitemap URLs
  - Search Analytics daily since Aug 2025
  - Pages and queries for the 28 days to 06 Dec compared with the 28 days before
  - Page × query and page × device breakdowns
- **Plausible** (the share-link API): pages, entry pages, sources, channels, countries, devices, weekly and daily trends, 30 days and 6 months.
- **Live crawl** of all 83 sitemap URLs, parsed with BeautifulSoup: title, description, canonical, H1, robots, JSON-LD types, OG tags, alt text, word count, dates.

## Headline

- **Search is recovering.** Weekly impressions have gone from about 2.1k (early Nov) to 7.8k (week of 30 Nov). Last 28 days: **207 clicks and 23.7k impressions**, against 133 clicks and 9.9k impressions in the previous 28 days. Average position looks worse (11.4 in November) only because Google now shows the site for many more long-tail queries. 868 distinct queries, against 416.
- **Indexing improved:** 72 of 83 URLs are indexed (68 on 12 Nov). The new WireGuard post (4 Dec) is already indexed.
- **Plausible's numbers are wrong, not just low.** It reports **99.87% US** visitors, while GSC puts the UK top for clicks (GBR 56, USA 28). The cause is a proxy header bug, now fixed (A1). Until the fix deploys:
  - **Pageviews and Google referrals** in Plausible can be trusted. Plausible's 234 Google visitors in 30 days roughly matches GSC's 207 clicks in 28 days.
  - **Visitors, countries and "Direct"** can't.
- **Tracking outage on 18–19 Nov** (0 and 7 pageviews; Plausible was down). Leave those days out of trend comparisons.

## Analytics findings

| # | Finding | Status |
|---|---|---|
| A1 | The Worker proxies `/api/event` to `plausible.jameskilby.cloud`, which is behind Cloudflare. The subrequest arrives with a `cf-connecting-ip` holding the **Worker's egress IP**. Plausible CE reads `x-plausible-ip`, then `cf-connecting-ip`, then `x-forwarded-for`, so the `X-Forwarded-For` we set was ignored. Effects: GeoIP says US, unique visitors collapse (week of 30 Nov showed 18 "visitors" for ~500 pageviews), and the datacentre-bot filter can't see real IPs. That probably inflates "Direct", which is 62%. | **Fixed in #259** (`X-Plausible-IP`) |
| A2 | `404.html` loaded `script.js`, so every 404 counted as a pageview. `/wp-login.php` (11 visitors) and `/2022/` (10) appear in Top Pages. | **Fixed in #259**: sends a `404` custom event instead. **You need to add a `404` goal in Plausible.** |
| A3 | Expect a step change from the deploy: more unique visitors, a real country mix, and possibly less Direct. Don't compare visitor counts across the deploy date. | Note |
| A4 | Optional: Plausible's outbound-link and file-download tracking aren't enabled. They would show which external references readers actually click. | Not done |

## SEO findings, GSC and Plausible together

### Where traffic comes from (last 28–30 days)
| Page | GSC clicks / impr / pos | Plausible visitors | Note |
|---|---|---|---|
| UniFi DHCP Option 43 | 33 / 1,908 / 7.3 | 109 | Top post on both. `unifi dhcp option 43`: position 2.9, CTR about 7%. |
| UDM Beast | 29 / 1,777 / 7.8 | 59 | Impressions +1,028. The title fix (`review` intent) is working: `dream machine beast review` got a click. |
| SemaphoreUI | 22 / 2,165 / 14.7 | 90 | `semaphoreui` 172 impressions at position 9 with 0 clicks. The `docker compose` variants are about 100 impressions at position 7–9. |
| Octopus Agile calculator | 18 / 393 / 17.1 | 28 | Best CTR on the site (4.6%). |
| Packer vSphere | 15 / 1,306 / 24.8 | 53 | Impressions +837, but mostly at low positions. |
| Ubuntu disk expansion | 14 / 1,320 / 9.6 | 38 | 197 words. Thin, but it earns traffic. |

### S1 · High · `/2018/03/cloudflare/` (2,486 impressions, 2 clicks)
It shows at position 1.0 for `cdn service`, `best web application firewall software` and similar, with zero clicks. These are almost certainly AI-Overview or "things to know" citation impressions on desktop, not real top-ranking positions. Don't optimise for those queries. The real queries are `is cloudflare free` (113 impressions, position 9.9) and `is cloudflare cdn free`. **Content:** fold it into the refreshed Workers free-tier post (S1 of the 12 Nov audit) and 301 the old URL to it.

### S2 · High · The brand query `james kilby`: 1,539 impressions, position 7, 1 click
The title and H1 changes from November have shipped. **Code fix in #259:** the About page is now a `ProfilePage` with `mainEntity` pointing at `#person` (sameAs links to GitHub, X and LinkedIn), replacing a generic `Article`. **Content:** the About page has 261 words and **0 internal links in the body**. Link it to the `/lab/`, `/vmc/` and `/media/` hubs and the best posts, and add a photo with real alt text. If the other James Kilbys rank above you, more words won't fix that; links from LinkedIn, GitHub and the VMUG pages to the About URL will.

### S3 · High · `/vmc/` (660 impressions, 0 clicks, position 15.7; −170 impressions)
Still a page of links. Queries: `vmc on aws`, `vmware cloud on aws documentation`, `vmware vmc`. The November recommendation (a real hub with FAQ, host types and Broadcom licensing) still stands.

### S4 · Medium · AI stack Part 1 is sliding
373 impressions at **position 21.6**, against 425 at **position 4.6** in the previous 28 days. That is the biggest position loss on the site. Plausible: 54 visitors, scroll depth 29%, so most readers don't get far. Refresh the tool and model versions, and put a summary or architecture diagram near the top.

### S5 · Medium · Engagement (Plausible)
- `/media/` gets 26 visitors, all of whom bounce with 0 s duration. The pageviews are likely bots arriving direct. Recheck after A1.
- `/lab/` has 95% bounce and 1 s visit duration as an entry page, while GSC shows 1,072 impressions (`homelab`, `homelab hardware`). The page doesn't hold people. Add links into the lab-update and hardware posts near the top.
- `/vmc/` as an entry page has a 996 s visit duration and 50% bounce. The people who land there use it. Worth building out (S3).

### S6 · Low · Metadata (WordPress)
- **13 descriptions are auto-excerpts cut off mid-sentence** (down from 21):
  - money-saving-uk-version, nutanix-ce, 2018/03/cloudflare, and-now-for-something-completely-different
  - whats-in-my-backpack, aws-solution-architect-associate, cloudflare-workers-limits-of-the-free-tier, lab-update-part-2-storage
  - wrangler-and-node-versions, homelab-bad-days-almost, can-you-really-squeeze-96tb-in-1u, warp-the-intelligent-terminal, octopus-agile-battery-solar-calculator

  I tested a pipeline fallback that cuts to the last whole sentence. It only helped 7 of the 13 and often produced a weak first sentence, so these need real Rank Math descriptions.
- **About 25 titles are over 60 characters.** The pipeline already drops the " - James Kilby" suffix, so what remains is the Rank Math title itself. Worst: vsphere-power-management (74), ai-stack (72), web-development-improvements (71), octopus (69).
- **Bulk `dateModified` bumps:** 48 posts show a modified date of 16–17 Nov or 5 Dec, including posts from 2018. If those were link or typo sweeps, that's fine. But if every sweep bumps the date, Google learns to ignore `lastmod`. Bump modified dates only for substantive edits.

## Index coverage (83 sitemap URLs)

| State | 11-12 | 12-08 |
|---|---|---|
| Submitted and indexed | 68 | **72** |
| Crawled – not indexed | 9 | 5 |
| Discovered – not indexed | 2 | 3 |
| Unknown to Google | 2 | 2 |
| Excluded by noindex (stale) | 1 | 1 |

- **Crawled, not indexed:** lab-storage, veeamon2020, my-first-pull, analytics-in-a-privacy-focused-world, and the 2025/10 static-site post (cannibalised; see S3 of the 12 Nov audit).
- **Discovered, not indexed:** apple-content-caching, web-development, time-in-a-vmc-environment.
- **Unknown to Google:** lab-update-part-3-network, homelab-bad-days-almost.
- **`/evs/`:** Google last crawled it on 2026-06-20, when it was noindexed, and hasn't been back. **Request indexing in GSC.** Do the same for `time-in-a-vmc-environment`.
- 0 canonical mismatches, and the sitemap shows 0 errors.

## Technical (live crawl, 83 URLs). All clean.
- 83/83 return 200, with a self-canonical and exactly one H1.
- OG image and `summary_large_image` on every page; no images missing alt text.
- JSON-LD parses everywhere, with TechArticle on 76 pages and a BreadcrumbList on 82.
- Authors resolve to `James Kilby` on all posts.
- The 404 page served a `rel=canonical` to the homepage. Removed in #259.

## To do
1. **Merge #259**, then add the `404` goal in Plausible.
2. **GSC:** request indexing for `/evs/` and `/2025/12/time-in-a-vmc-environment/`.
3. **WordPress:**
   - Internal links and a photo on the About page.
   - Write the 13 descriptions.
   - Refresh AI stack Part 1.
   - Consolidate `/2018/03/cloudflare/` into the Workers free-tier post.
   - Build out the `/vmc/` hub.
   - Pull the 12 Nov audit's S3 and S4 (consolidate and prune) forward.
4. **Re-measure in about 4 weeks.** Baseline: 207 clicks, 23.7k impressions, 72 indexed.
