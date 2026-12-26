# TODO: jameskilby.co.uk

The single open-work list for the site. Last reviewed 2026-12-26 (WordPress, Cloudflare and privacy items) and 2026-12-17 against the live site, Search Console and Plausible.

- Tick items here as they ship, and link the PR.
- Evidence is in [`docs/seo/`](seo/). Item codes such as S1 or A2 refer to [`site-audit-2026-12-08.md`](seo/site-audit-2026-12-08.md). The monthly numbers are in [`seo/monthly/`](seo/monthly/).

## Where things stand (2026-12-17)

| Signal | 2026-12-08 audit | 2026-12-17 | Target |
|---|---|---|---|
| Clicks / impressions, last 28 days | 207 / 23.7k (to 6 Dec) | 230 / 26.0k (to 14 Dec) | Up |
| `james kilby` search position | 7 (1,539 impressions, 1 click) | 7.1 (1,945 impressions, 1 click) | Top 3 |
| Sitemap URLs indexed | 72 of 83 | 72 of 83 | More |
| `/2018/03/cloudflare/` | 2,486 impressions, 2 clicks | 2,832 impressions, 2 clicks | Merged and redirected |

Re-measure around 2026-01-05, four weeks after #259 deployed. Plausible's visitor and country numbers are comparable only from 2026-12-09 onwards.

Shipped since 2026-12-08: #259 (Plausible visitor IPs, 404s tracked as an event, About page as `ProfilePage`), #261 (honest modified dates, redirects data file, monthly report), #262 (monthly link check). In WordPress: all 13 truncated descriptions rewritten, the `/vmc/` hub built out with a FAQ, About page links and photo added, and titles over 60 characters cut from about 25 to 9.

---

## Search Console (James)

- [ ] Request indexing of `/evs/`. Google still holds the June noindex: last crawl 2026-06-20.
- [ ] Request indexing of `/2025/12/time-in-a-vmc-environment/` (Discovered, not indexed).
- [ ] Optional: request indexing of `apple-content-caching` and `web-development`. Both are now "URL is unknown to Google".

## Plausible (James)

- [ ] Check that the `404` goal exists (Site settings → Goals → custom event `404`). The conversions report for 9–16 Dec is empty. *(A2)*
- [ ] Optional: turn on outbound-link and file-download tracking. *(A4)*

## Cloudflare dashboard (James)

- [ ] **Turn off Email Address Obfuscation** (Security → Settings, or Scrape Shield). It still rewrites code samples on 5 posts into `/cdn-cgi/l/email-protection` links that 404 for crawlers: monitoring-vmc-part-1, runecast-remediation-scripts, managing-my-homelab-with-semaphoreui, how-i-deploy-my-blog-as-a-static-website…, vsphere-power-management-driven-by-ansible. No rebuild needed. Verify: `curl -s https://jameskilby.co.uk/2025/09/managing-my-homelab-with-semaphoreui/ | grep -c email-protection` → `0`.
- [ ] **Purge Everything** (Caching → Configuration). Three draft-only screenshots removed from the site on 2026-12-26 (`2026/12/homelab-power-widget-diagram.png`, `Unifi-Protect-Storage-Config.png`, `Unifi-Protect-Storage-Config-edited.png`) are still served from an upper cache layer that purge-by-URL doesn't reach. Verify: each returns 404.
- [ ] **Email spoofing protection (DNS).** The MX points at `mail.jameskilby.co.uk`, which doesn't exist, and there is no SPF or DMARC. If nothing sends as `@jameskilby.co.uk`: delete that MX, add a null MX (`MX 0 .`), TXT `@` `v=spf1 -all` and TXT `_dmarc` `v=DMARC1; p=reject; adkim=s; aspf=s`.

## GitHub Pages (James)

- [ ] Fix `https://jameskilbynet.github.io/AgileBatteryPredicter/example_report.html`, which returns 404. It's linked from the Octopus Agile calculator post.

## WordPress content (James)

- [ ] **Cloudflare posts:** fold `/2018/03/cloudflare/` (`is cloudflare free`) into a refreshed `cloudflare-workers-limits-of-the-free-tier`, then add the 301 to `data/redirects.json`. *(S1)*
- [ ] **AI stack Part 1** (`my-self-hosted-ai-stack-a-technical-deep-dive`): it was at position 4.6 in early November and is now at 21.6. Refresh the tool and model versions and put a summary or diagram near the top. The 68-character title also needs cutting. *(S4)*
- [ ] **`/lab/`:** it has 1,118 impressions at position 25, a 95% bounce rate and only 2 internal links in the body. Link the lab-update and hardware posts near the top. *(S5)*
- [ ] **About page:** add a link to `/media/` and to 2–3 of the best posts. For the brand query, links from LinkedIn, GitHub and VMUG profiles to the About URL matter more than on-page changes. *(S2)*
- [ ] **Lab update series:** merge parts 1, 3 and 5 (295, 177 and 216 words) into one current guide or into `/lab/`, then 301 the parts.
- [ ] **Not-indexed posts:** lab-storage, veeamon2020, my-first-pull, analytics-in-a-privacy-focused-world, and the 2025/10 static-site post, which competes with other Cloudflare posts. Decide for each whether to expand, merge or leave it. Diary posts are fine to leave.
- [ ] **Thin pages that get traffic:** ubuntu-disk-expansion-steps (199 words) and unifi-dhcp-option-43 (401 words). Aim for more than 600 words, with steps, commands and troubleshooting.
- [ ] **Titles over 60 characters (9 left):** the worst is vsphere-power-management-driven-by-ansible at 74.

## Typo patches

- [ ] Work through [`typo-patches-pending.md`](typo-patches/typo-patches-pending.md) by hand in WordPress. A check on 2026-12-17 found 74 of its 130 patches still unfixed on the live site. Delete `docs/typo-patches/` when it's done.

## WordPress (James)

- [ ] Rename the `admin` login (the author slug is already `james-kilby`). Cloudflare Access protects the login page, so this is low risk.
- [ ] Tidy the 61 drafts; several are empty placeholders. Five unused draft images were left in the media library on purpose.

## Code (lower priority)
- [ ] Replace the Credly badge embeds (About page and one certification post) with static badge images linking to Credly: removes Credly's script and frames.
- [ ] Load Utterances comments only when a reader asks for them (83 posts), so GitHub doesn't see every reader.
- [ ] Click-to-play placeholders for the YouTube and Acast players on `/media/`.

- [ ] Stop inventing alt text from filenames: leave `alt=""` and report missing alt instead.
- [ ] 1200×630 share cards for posts whose featured image is under 1200 px wide.
- [ ] Article `image` fallback for posts without a featured image.
- [ ] Archive titles and descriptions, and `og:type` on archives.

## Later / strategy

- [ ] Make 2–3 big categories (Homelab, VMware, AI) into indexed hubs, but only after writing a real intro for each.
- [ ] Backlinks: vExpert and VMUG profiles, and community posts linking to the flagship guides.
- [ ] Optional `humans.txt`.
