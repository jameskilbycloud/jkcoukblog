/**
 * Cloudflare Pages Advanced Mode Worker
 *
 * This worker runs on ALL requests (including static files) to jameskilby.co.uk
 * Provides smart HTML caching with KV storage and selective purge
 *
 * Features:
 * - Smart TTL: 5min homepage, 15min recent posts, 1hr old posts
 * - Selective cache purge via /.purge endpoint
 * - Falls back to Cache API if KV unavailable
 * - Serves static assets from Pages
 * - Soft-404 guard: when the Pages project is in SPA mode, ASSETS returns
 *   index.html (200) for missing paths. We gate on a build-time manifest of
 *   real content paths and convert unknown paths into a real 404 so Bing /
 *   Google don't index ghost URLs.
 */

// Build-time substitution: scripts/generate_path_manifest.py replaces the
// placeholder below with an Array literal of all legitimate HTML paths
// before `cp _worker.template.js public/_worker.js` in the deploy workflow.
// If the placeholder is still present (local dev / template unchanged) the
// soft-404 guard is disabled — the worker behaves exactly as before.
const PATH_MANIFEST_RAW = /*__PATH_MANIFEST_START__*/["/","/2017/05/money-saving-uk-version","/2018/01/lab-storage","/2018/01/nutanix-ce","/2018/03/aws-for-beginners1","/2018/03/cloudflare","/2018/04/nutanix-life-cycle-manager","/2018/05/aws-status-page-monitoring-included","/2018/06/nutanix-command-reference-guide","/2018/10/and-now-for-something-completely-different","/2018/12/new-laptop","/2019/01/whats-in-my-backpack","/2019/02/lab-storage-2","/2019/12/aws-solution-architect-associate","/2019/12/monitoring-vmc-part-1","/2020/06/veeamon2020","/2020/07/i3en","/2020/07/nutanix-ncp","/2020/09/vmc-host-errors","/2020/09/vmware-certified-master-specialist-hci-2020","/2020/12/my-first-pull","/2021/01/hashicorp-packer","/2021/01/my-home-office-setup-upgrades","/2021/02/apple-content-caching","/2022/01/cloudflare-workers-limits-of-the-free-tier","/2022/01/lab-update-part-1-compute","/2022/01/lab-update-part-2-storage","/2022/01/lab-update-part-3-network","/2022/01/lab-update-part-5-desired-workloads","/2022/01/web-development","/2022/01/wrangler-and-node-versions","/2022/10/how-i-moved-my-wordpress-site-to-cloudflare-pages","/2022/10/starlink","/2022/11/homelab-bad-days-almost","/2022/12/100gb-s-in-my-homelab-sort-of","/2022/12/forcing-an-upgrade-to-vsphere-8","/2022/12/use-portainer-in-a-homelab-with-github","/2023/04/intel-optane","/2023/05/homelab-storage-refresh-part-1","/2023/05/how-to-take-a-wordpress-site-and-publish-it-as-a-static-site-on-cloudflare-pages","/2023/05/runecast-remediation-scripts","/2023/10/going-out-with-a-bang","/2023/10/vgpu-setup-in-my-homelab","/2023/11/advanced-deploy-vmware-vsphere-7-x-3v0-22-21n","/2023/11/analytics-in-a-privacy-focused-world","/2023/11/configuring-a-zen-internet-and-city-fibre-connection-with-a-3rd-party-router","/2023/11/truenas-scale-useful-commands","/2023/11/vsan-esa-and-the-improvements-it-brings-to-vmc","/2024/01/holodeck-cpu-fixes","/2024/01/multihost-holodeck-vcf","/2024/06/unifi-dhcp-option-43","/2024/07/new-nodes","/2024/09/can-you-really-squeeze-96tb-in-1u","/2024/09/home-network-upgrade","/2024/10/self-hosting-ai-stack-using-vsphere-docker-and-nvidia-gpu","/2024/12/zfs-on-vmware","/2025/01/how-i-migrated-from-pocket-to-hoarder-and-introduced-some-ai-along-the-way","/2025/04/warp-the-intelligent-terminal","/2025/05/vmc-quick-sizing-guide","/2025/08/vmc-host-deepdive","/2025/09/managing-my-homelab-with-semaphoreui","/2025/10/how-i-deploy-my-blog-as-a-static-website-with-github-actions-and-cloudflare","/2025/12/time-in-a-vmc-environment","/2025/12/ubuntu-disk-expansion-steps","/2025/12/vsan-cluster-shutdown","/2026/01/using-content-libraries-in-vmc-to-deploy-software-faster","/2026/01/web-development-improvements","/2026/02/automating-the-deployment-of-my-ai-homelab-and-other-improvements","/2026/03/my-self-hosted-ai-stack-a-technical-deep-dive","/2026/03/octopus-agile-battery-solar-calculator","/2026/04/automated-vcf-9-offline-depot","/2026/04/my-self-hosted-ai-stack-infrastructure-deep-dive-part-2","/2026/04/new-vmc-host-i7i-metal-24xl","/2026/04/packer-vsphere-golden-images","/2026/04/vsphere-power-management-driven-by-ansible","/2026/06/ubiquiti-udm-beast","/2026/12/unifi-wireguard-on-demand-vpn","/about-james-kilby-solution-architect","/category/ansible","/category/apple","/category/artificial-intelligence","/category/automation","/category/aws","/category/cloudflare","/category/consulting","/category/containers","/category/devops","/category/docker","/category/github","/category/homelab","/category/homelab/page/2","/category/homelab/page/3","/category/hosting","/category/kubernetes","/category/mikrotik","/category/money","/category/networking","/category/nutanix","/category/nvidia","/category/personal","/category/runecast","/category/storage","/category/synology","/category/traefik","/category/truenas-scale","/category/ubuntu","/category/unifi","/category/veeam","/category/vexpert","/category/vmware","/category/vmware/page/2","/category/vmware/page/3","/category/vmware/vcf","/category/vmware/vmware-cloud-on-aws","/category/vmware/vsan-vmware","/category/vsphere","/category/wordpress","/changelog","/evs","/homelab-software","/lab","/media","/page/2","/page/3","/page/4","/page/5","/page/6","/page/7","/privacy-policy-2","/stats","/tag/account-setup","/tag/ai","/tag/analytics","/tag/ansible","/tag/apple","/tag/architecture","/tag/artificial-intelligence","/tag/automation","/tag/aws","/tag/bash","/tag/blog","/tag/blogging","/tag/brew","/tag/cache","/tag/certification","/tag/certifications","/tag/charity","/tag/city-fibre","/tag/cli","/tag/clickhouse","/tag/cloudflare","/tag/cloudflare-pages","/tag/comfyui","/tag/containers","/tag/content-library","/tag/cpu","/tag/desired-state","/tag/devops","/tag/dhcp","/tag/disk-expand","/tag/docker","/tag/dream-machine","/tag/energy","/tag/epic","/tag/failure","/tag/free","/tag/git","/tag/github","/tag/github-actions","/tag/hashicorp","/tag/hoarder","/tag/holodeck","/tag/homebrew","/tag/homelab","/tag/homelab/page/2","/tag/homelab/page/3","/tag/homeoffice","/tag/hosting","/tag/https","/tag/i7i","/tag/iac","/tag/infrastructure","/tag/ingress","/tag/intel","/tag/lambda","/tag/langfuse","/tag/lets-encrypt","/tag/macbook-air","/tag/mikrotik","/tag/minio","/tag/multihost","/tag/n8n","/tag/nas","/tag/networking","/tag/nginx","/tag/node","/tag/ntp","/tag/nutanix","/tag/nvidia","/tag/nvme","/tag/octopus","/tag/ollama","/tag/openwebui","/tag/optane","/tag/option-43","/tag/packer","/tag/plausible","/tag/postgresql","/tag/powercli","/tag/privacy","/tag/qdrant","/tag/redis","/tag/reference","/tag/reverse-proxy","/tag/rnli","/tag/runecast","/tag/runners","/tag/searxng","/tag/self-hosted","/tag/semaphore","/tag/sizing","/tag/smart-home","/tag/sre","/tag/ssd","/tag/starlink","/tag/storage","/tag/supermicro","/tag/synology","/tag/traefik","/tag/trim","/tag/truenas","/tag/truenas-scale","/tag/tunnel","/tag/ubiquiti","/tag/ubuntu","/tag/unifi","/tag/unmap","/tag/upgrade","/tag/vcap","/tag/vcf","/tag/vcf-9","/tag/vcf-offline-depot","/tag/veeam","/tag/veeamon","/tag/vexpert","/tag/vgpu","/tag/vlan911","/tag/vmc","/tag/vmware","/tag/vmware-cloud-on-aws","/tag/vmware/page/2","/tag/vpn","/tag/vsan","/tag/vsan-esa","/tag/vsphere","/tag/vsphere-8","/tag/warp","/tag/watchguard","/tag/wfh","/tag/wireguard","/tag/wordpress","/tag/workers","/tag/zen-internet","/tag/zfs","/tag/zoom","/vmc","/vmc-analyzer"]/*__PATH_MANIFEST_END__*/;
const PATH_MANIFEST = PATH_MANIFEST_RAW ? new Set(PATH_MANIFEST_RAW) : null;

// Precomputed lookup: bare-slug → /YYYY/MM/slug/ path.
// Used by the flat-slug legacy redirect (see request handler). Built once
// at cold start from the same manifest; O(N) init, O(1) per request. Only
// meaningful when PATH_MANIFEST is present (post-stamping).
const SLUG_TO_DATED_PATH = (() => {
  if (!PATH_MANIFEST) return null;
  const map = new Map();
  const DATED = /^\/(\d{4})\/(\d{2})\/([^/]+)$/;
  for (const entry of PATH_MANIFEST) {
    const m = entry.match(DATED);
    if (m) map.set(m[3], entry);
  }
  return map;
})();

// Build-time substitution: scripts/stamp_worker_manifest.py reads the
// Content-Security-Policy line from the repo-root `_headers` file and
// replaces the placeholder below with that string literal. `_headers`
// stays the single source of truth — the worker just consumes it so
// CSP ships on every worker-built Response (Pages does NOT layer
// `_headers` rules over Response objects returned by `_worker.js`;
// only `env.ASSETS.fetch()` responses get them). If the placeholder
// is still `null` (template unchanged, local dev) CSP is omitted —
// same as before, fail-open.
const CSP_FROM_HEADERS = /*__CSP_FROM_HEADERS_START__*/"default-src 'self'; script-src 'self' 'unsafe-inline' plausible.jameskilby.cloud utteranc.es static.cloudflareinsights.com cdn.credly.com cdn.youracclaim.com 'unsafe-hashes' 'sha256-+0sPcvywNXqwNpnVPwntCstV2G3kAPUyE77xGzbZr7g=' 'sha256-1jAmyYXcRq6zFldLe/GCgIDJBiOONdXjTLgEFMDnDSM=' 'sha256-6QYegskOsxyMqDMz/1/dfIM4ZmLDUVoGAobLOW0bnBE=' 'sha256-7F5x4Y6o79pOe5920cBsItHZ8G6O1vdV8XGcWG/eWGE=' 'sha256-FVzC2JpGNv45prICvPCadmKf+wnLz6Eem3UQaAnTK/4=' 'sha256-G0QTUq7VqXlPxHhDVLLUVRQ2B9F52kVDR6LeQe5DY+g=' 'sha256-IwrEa1E4CrNiI4S7JBHGuxpd7EqQQQFuqX+twOVDGZA=' 'sha256-OmoKdiZzpvgnRTiekpOr2uXSFvhbX3lKgO1uK04/X6M=' 'sha256-R/IDcHGz2dABudLOLxxg5whEsG7BJAilOzWt+V0rfhE=' 'sha256-bDPh3aOehooLPQCAkPaTR4KJ+eZDkk+6CRXTXaFhveg='; style-src 'self' 'unsafe-inline'; img-src 'self' data: https:; font-src 'self' data:; connect-src 'self' plausible.jameskilby.cloud cloudflareinsights.com; frame-src https://www.youtube.com https://player.vimeo.com https://embed.acast.com https://utteranc.es https://plausible.jameskilby.cloud https://www.credly.com https://www.youracclaim.com; object-src 'none'; base-uri 'self'; form-action 'self'; frame-ancestors 'self'"/*__CSP_FROM_HEADERS_END__*/;

// Build-time substitution: scripts/stamp_worker_manifest.py replaces the
// placeholder with the "redirects" object from data/redirects.json —
// { "/old/path": "/new/path/" }, keys without a trailing slash. Entries come
// from scripts/report_404s.py (real 404s seen in Plausible), reviewed in a PR.
// The stamper refuses targets that aren't live pages and sources that are,
// so this map can never point at a 404 or shadow real content.
const REDIRECTS_RAW = /*__REDIRECTS_START__*/null/*__REDIRECTS_END__*/;
const REDIRECTS = REDIRECTS_RAW ? new Map(Object.entries(REDIRECTS_RAW)) : null;

// Browser cache budget for HTML — matches the `_headers` `/*.html` and `/2*`
// rules (max-age=300, must-revalidate). Kept separate from the smart KV TTL
// (getTTL): `_headers` rules are NOT layered onto worker-built Responses, so
// this header is what browsers actually see on HIT/MISS. A short browser
// window keeps deploys and KV purges meaningful for repeat visitors;
// revalidation after 300s rides the ETag/Last-Modified 304 path, which is
// cheap. The KV/edge caches keep their own longer absolute-expiry TTLs.
const BROWSER_HTML_CACHE_CONTROL = 'public, max-age=300, must-revalidate';

/**
 * Is this path a known content URL?
 *
 * Returns true if the manifest is missing (fail-open during local dev), or
 * if the path matches one of the valid HTML paths baked at build time. A
 * path is normalised by stripping the trailing slash except for '/' itself
 * so '/about-me' and '/about-me/' both resolve.
 */
function isKnownContentPath(path) {
  if (!PATH_MANIFEST) return true;
  if (path === '/' || path === '/index.html') return true;
  const normalised = path.length > 1 && path.endsWith('/') ? path.slice(0, -1) : path;
  return PATH_MANIFEST.has(normalised) || PATH_MANIFEST.has(normalised + '/');
}

/**
 * Build a 404 response. Tries to serve /404.html from ASSETS; falls back to
 * a tiny inline body if that file isn't present.
 */
async function buildNotFoundResponse(env, hostname) {
  try {
    const notFoundReq = new Request('https://internal/404.html');
    const r = await env.ASSETS.fetch(notFoundReq);
    if (r.ok) {
      const body = await r.text();
      return new Response(body, {
        status: 404,
        headers: {
          'Content-Type': 'text/html; charset=utf-8',
          'Cache-Control': 'public, max-age=60, must-revalidate',
          'X-Cache-Status': 'SOFT404-FIXED',
          'X-Worker': 'advanced-worker',
          'X-Robots-Tag': 'noindex',
          ...getSecurityHeaders(hostname)
        }
      });
    }
  } catch (_) {
    // fall through to inline body
  }
  return new Response(
    '<!doctype html><meta charset=utf-8><title>Not Found</title><h1>404 Not Found</h1>',
    {
      status: 404,
      headers: {
        'Content-Type': 'text/html; charset=utf-8',
        'Cache-Control': 'public, max-age=60, must-revalidate',
        'X-Cache-Status': 'SOFT404-FIXED',
        'X-Worker': 'advanced-worker',
        'X-Robots-Tag': 'noindex',
        ...getSecurityHeaders(hostname)
      }
    }
  );
}

export default {
  async fetch(request, env, ctx) {
    const url = new URL(request.url);
    const path = url.pathname;

    // ── www → non-www redirect (301 permanent) ───────────────────────────────
    // Must be first — _redirects is ignored in Advanced Mode Worker deployments.
    // Fixes Googlebot crawl errors on www.jameskilby.co.uk (GSC: "Problems last week").
    if (url.hostname === 'www.jameskilby.co.uk') {
      return Response.redirect(`https://jameskilby.co.uk${url.pathname}${url.search}`, 301);
    }
    // ────────────────────────────────────────────────────────────────────────

    // ── /feed/ → /feed/index.xml (301 permanent) ────────────────────────────
    // _redirects is ignored in Advanced Mode Worker mode, so the redirect must
    // live here. Without this, /feed/ would 404 (the meta-refresh HTML shim
    // was deleted because Google read it as a soft redirect when listed in
    // the sitemap).
    if (path === '/feed' || path === '/feed/') {
      return Response.redirect('https://jameskilby.co.uk/feed/index.xml', 301);
    }
    // ────────────────────────────────────────────────────────────────────────

    // ── /YYYY/MM/DD/<slug>/ → /YYYY/MM/<slug>/ (301 permanent) ──────────────
    // Legacy WordPress permalink format included the day. The static
    // generator emits /YYYY/MM/<slug>/ only, so day-format URLs from old
    // backlinks, archived snapshots and shared social-card links 404 with
    // no recovery. Rewrite to the monthly canonical so link equity isn't
    // lost. Matches /<4-digit>/<2-digit>/<2-digit>/<rest> only — won't
    // collide with /wp-content/... or other top-level paths.
    const dayPermalinkMatch = path.match(/^\/(\d{4})\/(\d{2})\/\d{2}\/(.+)$/);
    if (dayPermalinkMatch) {
      const [, year, month, rest] = dayPermalinkMatch;
      return Response.redirect(
        `https://jameskilby.co.uk/${year}/${month}/${rest}${url.search}`,
        301
      );
    }
    // ────────────────────────────────────────────────────────────────────────

    // ── Data-driven redirects (data/redirects.json, 301 permanent) ──────────
    if (REDIRECTS) {
      const key = path.length > 1 ? path.replace(/\/+$/, '') : path;
      const target = REDIRECTS.get(key);
      if (target) {
        return Response.redirect(`https://jameskilby.co.uk${target}${url.search}`, 301);
      }
    }
    // ────────────────────────────────────────────────────────────────────────

    // ── /about-me/ → /about-james-kilby-solution-architect/ (301 permanent) ─
    // The About Me page slug was renamed in WordPress (probably via a
    // Rank Math / permalink-manager rewrite); the old URL now 404s,
    // breaking external backlinks, social-card shares and historical mentions.
    // Preserve link equity with a permanent redirect to the new slug.
    if (path === '/about-me' || path === '/about-me/') {
      return Response.redirect(
        `https://jameskilby.co.uk/about-james-kilby-solution-architect/${url.search}`,
        301
      );
    }
    // ────────────────────────────────────────────────────────────────────────

    // ── Flat-slug legacy redirect (/slug/ → /YYYY/MM/slug/) ─────────────────
    // Original permalink structure was flat /slug/; migration to /YYYY/MM/slug/
    // left ~150 external backlinks pointing at the old form. Historically
    // handled via _redirects, but that file caps at 100 static rules on the
    // Cloudflare Pages free plan — everything past the limit was silently
    // dropped and returning 404s (visible in GSC coverage). Handling it here
    // has no rule-count limit and stays correct as new posts are added: the
    // SLUG_TO_DATED_PATH map is rebuilt from PATH_MANIFEST on every deploy.
    //
    // Guarded by `!isKnownContentPath` so real static pages (/lab/, /vmc/,
    // /media/, /homelab-software/, /about-james-kilby-solution-architect/) are
    // NOT redirected — they're already in the manifest.
    const flatSlugMatch = path.match(/^\/([^/]+)\/?$/);
    if (flatSlugMatch && !isKnownContentPath(path) && SLUG_TO_DATED_PATH) {
      const datedPath = SLUG_TO_DATED_PATH.get(flatSlugMatch[1]);
      if (datedPath) {
        return Response.redirect(
          `https://jameskilby.co.uk${datedPath}/${url.search}`,
          301
        );
      }
    }
    // ────────────────────────────────────────────────────────────────────────

    // ── Historical typo-slug redirects (301 permanent) ──────────────────────
    // Slugs that were fixed after posts went out. Two entries in _redirects
    // covered these before we moved every redirect into the worker.
    if (path === '/2025/04/warp-the-inteligent-terminal/' || path === '/2025/04/warp-the-inteligent-terminal') {
      return Response.redirect(
        `https://jameskilby.co.uk/2025/04/warp-the-intelligent-terminal/${url.search}`,
        301
      );
    }
    if (path === '/category/artificial-inteligence/' || path === '/category/artificial-inteligence') {
      return Response.redirect(
        `https://jameskilby.co.uk/category/artificial-intelligence/${url.search}`,
        301
      );
    }
    // ────────────────────────────────────────────────────────────────────────

    // ── Google Search Console 404 clean-up (301 permanent) ──────────────────
    // URLs that GSC surfaced as 404s and don't correspond to real content:
    //
    // - /blog/ and /blog       — the homepage IS the blog; some external link
    //                            or crawler assumed /blog/ existed
    // - /404/ and /404         — Google indexed the literal reserved slug
    //                            (probably a bad internal link at some point)
    // - /markdown/ and /markdown — the markdown-export API has year-scoped
    //                              subpaths but no root landing page
    // - /2025/03/portainer-agent-on-synology-dsm/ — a phantom URL not in git
    //                            history; the closest real content is the
    //                            existing Portainer post from 2022/12
    //
    // Redirect the first three to '/' (homepage covers all their intent),
    // and the phantom Portainer URL to the actual Portainer post so any
    // remaining backlink still lands on relevant content.
    if (
      path === '/blog' || path === '/blog/' ||
      path === '/404' || path === '/404/' ||
      path === '/markdown' || path === '/markdown/'
    ) {
      return Response.redirect(`https://jameskilby.co.uk/${url.search}`, 301);
    }
    if (
      path === '/2025/03/portainer-agent-on-synology-dsm' ||
      path === '/2025/03/portainer-agent-on-synology-dsm/'
    ) {
      return Response.redirect(
        `https://jameskilby.co.uk/2022/12/use-portainer-in-a-homelab-with-github/${url.search}`,
        301
      );
    }
    // ────────────────────────────────────────────────────────────────────────

    // ── Admin / diagnostic endpoints ────────────────────────────────────────
    // These must be checked BEFORE the GET-only guard so POST purges work,
    // and BEFORE shouldCache so they are never accidentally cached.

    // Handle purge requests — requires POST + valid token (#18)
    if (path === '/.purge') {
      return handlePurge(request, env);
    }

    // Handle diagnostic endpoint — gated by PURGE_TOKEN (#17)
    if (path === '/diagnostic') {
      return handleDiagnostic(request, env);
    }

    // Handle trace endpoint — gated by PURGE_TOKEN (#17)
    if (path === '/trace') {
      return handleTrace(request, env);
    }

    // Block indexing of the Cloudflare Pages preview domain. Serve a
    // disallow-all robots.txt so crawlers that honour robots.txt never fetch
    // any URL on pages.dev. HTML responses on this host also get
    // X-Robots-Tag: noindex via getSecurityHeaders() below.
    if (url.hostname === 'jkcoukblog.pages.dev' && path === '/robots.txt') {
      return new Response('User-agent: *\nDisallow: /\n', {
        headers: {
          'Content-Type': 'text/plain; charset=utf-8',
          'Cache-Control': 'public, max-age=3600',
          'X-Robots-Tag': 'noindex, nofollow'
        }
      });
    }
    // ────────────────────────────────────────────────────────────────────────

    // ── Soft-404 fix for the bare 404 page ───────────────────────────────────
    // /404.html exists in the static output (Cloudflare Pages uses it as the
    // SPA fallback), but a direct GET to /404 or /404.html previously returned
    // 200 with 404-styled content — a soft-404 that Google flags as
    // "Discovered – currently not indexed". Force the proper 404 status here.
    if (path === '/404' || path === '/404/' || path === '/404.html') {
      return buildNotFoundResponse(env, url.hostname);
    }
    // ────────────────────────────────────────────────────────────────────────

    // ── Plausible Analytics proxy ────────────────────────────────────────────
    // Serve script.js and /api/event from the same origin so:
    //  - ad blockers don't recognise the third-party host
    //  - the script is edge-cached at Cloudflare, not fetched from the VM
    //  - one fewer TLS handshake on the visitor's first paint
    // Must run before the GET-only guard below — /api/event is a POST.
    if (path === '/js/script.js' && request.method === 'GET') {
      return handlePlausibleScript(request);
    }
    if (path === '/api/event' && request.method === 'POST') {
      return handlePlausibleEvent(request);
    }
    // ────────────────────────────────────────────────────────────────────────

    // ── Homelab live power widget ────────────────────────────────────────────
    // POST (from Home Assistant, token-gated) stores the latest wattage plus a
    // rolling ~30-min history in KV; GET (public, same-origin) returns it for
    // the blog widget. Both must run before the GET-only guard and shouldCache.
    if (path === '/api/power' && request.method === 'POST') {
      return handlePowerPost(request, env);
    }
    if (path === '/api/power' && request.method === 'GET') {
      return handlePowerGet(env);
    }
    // ────────────────────────────────────────────────────────────────────────

    // ── VMware Cloud Sizer proxy (/vmc-analyzer/) ────────────────────────────
    // Owner-only: Cloudflare Access protects /api/sizer/*, and every route
    // re-verifies the Access JWT itself, so a missing or misconfigured Access
    // app fails closed instead of spending the CSP credential for anyone.
    // Before the GET-only guard (recommendation is a POST) and shouldCache.
    if (path.startsWith('/api/sizer/')) {
      return handleSizer(request, env, path);
    }
    // ────────────────────────────────────────────────────────────────────────

    // Only cache GET requests
    if (request.method !== 'GET') {
      return env.ASSETS.fetch(request);
    }
    
    // Handle test endpoint — gated by PURGE_TOKEN, same as /diagnostic and
    // /trace (#17). It only confirms the Advanced Mode worker is live, but
    // there's no reason to expose that publicly.
    if (path === '/test') {
      const token = request.headers.get('X-Purge-Token');
      if (!env.PURGE_TOKEN || token !== env.PURGE_TOKEN) {
        return new Response('Unauthorized', { status: 401 });
      }
      return new Response(JSON.stringify({
        message: 'Pages Functions are working!',
        timestamp: new Date().toISOString(),
        path: request.url,
        mode: 'advanced-worker'
      }), {
        headers: {
          'Content-Type': 'application/json',
          'X-Function-Test': 'SUCCESS',
          'X-Worker-Mode': 'advanced'
        }
      });
    }
    
    // Don't cache assets or special paths
    if (!shouldCache(path)) {
      return env.ASSETS.fetch(request);
    }
    
    // Try KV cache if available (with fallback to Cache API)
    if (env.HTML_CACHE) {
      return handleKVCache(request, env, ctx, path, url.hostname);
    }

    // Fallback to Cache API if KV not bound
    return handleCacheAPI(request, env, ctx, path, url.hostname);
  }
};

/**
 * Handle caching with KV (preferred method)
 *
 * `ctx` MUST be passed in so we can use ctx.waitUntil() for KV writes.
 * Referencing `ctx` from the enclosing scope would throw ReferenceError
 * because this is a module-top-level function, not a closure inside fetch().
 */
async function handleKVCache(request, env, ctx, path, hostname) {
  try {
    // Soft-404 guard: unknown content paths must never be cached or served
    // as 200. Runs BEFORE the KV lookup so poisoned historical entries
    // (written before this guard existed) stop bleeding through. See
    // scripts/purge_soft404_kv_cache.py for a one-shot cleanup of the
    // existing poisoned keys.
    if (!isKnownContentPath(path)) {
      return buildNotFoundResponse(env, hostname);
    }

    const cacheKey = `html:${path}`;
    const cachedRes = await env.HTML_CACHE.getWithMetadata(cacheKey, { type: 'text' });
    const cached = cachedRes && cachedRes.value;
    const cachedMeta = (cachedRes && cachedRes.metadata) || {};

    if (cached) {
      const etag = await computeETag(cached);
      const lastModified = cachedMeta.cached_at
        ? new Date(cachedMeta.cached_at).toUTCString()
        : new Date().toUTCString();

      // 304 Not Modified — Googlebot honours this and skips downloading the
      // body, which cuts our crawl-budget cost on pages that haven't changed.
      // If-Modified-Since is the path that actually fires for Googlebot (CF
      // Pages strips ETag on text/html 200, so crawlers never capture it for
      // If-None-Match). Both checks are wired so any client that does have
      // an ETag still gets a 304.
      if (matchesIfNoneMatch(request, etag) ||
          matchesIfModifiedSince(request, lastModified)) {
        return new Response(null, {
          status: 304,
          headers: {
            'ETag': etag,
            'Last-Modified': lastModified,
            'Cache-Control': BROWSER_HTML_CACHE_CONTROL,
            'X-Cache-Status': 'HIT-304',
            'X-Worker': 'advanced-worker-kv',
            ...getSecurityHeaders(hostname)
          }
        });
      }

      return new Response(cached, {
        headers: {
          'Content-Type': 'text/html; charset=utf-8',
          'Cache-Control': BROWSER_HTML_CACHE_CONTROL,
          'ETag': etag,
          'Last-Modified': lastModified,
          'X-Cache-Status': 'HIT',
          'X-Worker': 'advanced-worker-kv',
          ...getSecurityHeaders(hostname)
        }
      });
    }

    // Fetch from Pages assets
    const response = await env.ASSETS.fetch(request);

    // Don't cache non-successful responses
    if (!response.ok) {
      return response;
    }

    // Only cache HTML
    const contentType = response.headers.get('content-type') || '';
    if (!contentType.includes('text/html')) {
      return response;
    }

    // Clone before reading body
    const html = await response.text();
    const ttl = getTTL(path); // E: compute once
    const nowSec = Math.floor(Date.now() / 1000);
    const absExpiry = nowSec + ttl; // L: fixed absolute expiry stored in metadata

    // Store in KV without blocking the response. ctx.waitUntil keeps the
    // worker alive until the put completes — a bare fire-and-forget can be
    // aborted by the runtime when the response is sent.
    ctx.waitUntil(
      env.HTML_CACHE.put(cacheKey, html, {
        expiration: absExpiry, // L: absolute expiry — KV evicts after ttl seconds
        metadata: {
          cached_at: new Date(nowSec * 1000).toISOString(),
          path: path
        }
      }).catch(err => console.error('KV cache write failed:', err))
    );

    // Return with our headers (plus ETag/Last-Modified for crawl efficiency).
    const etag = await computeETag(html);
    const lastModified = new Date(nowSec * 1000).toUTCString();
    if (matchesIfNoneMatch(request, etag) ||
        matchesIfModifiedSince(request, lastModified)) {
      return new Response(null, {
        status: 304,
        headers: {
          'ETag': etag,
          'Last-Modified': lastModified,
          'Cache-Control': BROWSER_HTML_CACHE_CONTROL,
          'X-Cache-Status': 'MISS-304',
          'X-Worker': 'advanced-worker-kv',
          ...getSecurityHeaders(hostname)
        }
      });
    }
    return new Response(html, {
      status: response.status,
      headers: {
        'Content-Type': 'text/html; charset=utf-8',
        'Cache-Control': BROWSER_HTML_CACHE_CONTROL,
        'ETag': etag,
        'Last-Modified': lastModified,
        'X-Cache-Status': 'MISS',
        'X-Cache-TTL': ttl.toString(),
        'X-Worker': 'advanced-worker-kv',
        ...getSecurityHeaders(hostname)
      }
    });
  } catch (error) {
    // If KV fails, fall back to Cache API
    console.error('KV cache error:', error);
    return handleCacheAPI(request, env, ctx, path, hostname);
  }
}

/**
 * Fallback: Cache API (if KV unavailable, or if handleKVCache throws).
 *
 * `ctx` is required so the cache.put on a MISS can run via waitUntil
 * instead of blocking the response.
 */
async function handleCacheAPI(request, env, ctx, path, hostname = '') {
  // Mirror the KV-path soft-404 guard so the Cache-API fallback path (when
  // HTML_CACHE binding is missing) also refuses to serve ghost URLs.
  if (!isKnownContentPath(path)) {
    return buildNotFoundResponse(env, hostname);
  }

  const cache = caches.default;
  // Key on the path only, mirroring the KV path's pathname-based keys —
  // otherwise ?utm_source=… style tracking params fragment the cache into
  // unlimited per-query copies that each go stale on their own clock.
  const cacheKeyUrl = new URL(request.url);
  cacheKeyUrl.search = '';
  const cacheKey = new Request(cacheKeyUrl.toString(), { method: 'GET' });

  let response = await cache.match(cacheKey);

  if (response) {
    const newHeaders = new Headers(response.headers);
    // The stored copy carries the smart edge TTL — swap in the browser
    // budget before serving (same split as the KV path).
    newHeaders.set('Cache-Control', BROWSER_HTML_CACHE_CONTROL);
    newHeaders.set('X-Cache-Status', 'HIT');
    newHeaders.set('X-Worker', 'advanced-worker-cache-api');

    // Add security headers
    const securityHeaders = getSecurityHeaders(hostname);
    Object.entries(securityHeaders).forEach(([key, value]) => {
      newHeaders.set(key, value);
    });

    return new Response(response.body, {
      status: response.status,
      headers: newHeaders
    });
  }

  response = await env.ASSETS.fetch(request);

  if (response.ok && response.headers.get('content-type')?.includes('text/html')) {
    const responseToCache = response.clone();
    const newHeaders = new Headers(responseToCache.headers);

    // The stored copy keeps the smart TTL — caches.default uses the
    // response's Cache-Control for edge retention, so this is what gives
    // the fallback path its 5min/15min/1hr lifetimes. Browsers get the
    // separate 300s budget below (Pages' `_headers` rules do not apply to
    // worker-built Responses, so this header is what clients actually see).
    newHeaders.set('Cache-Control', `public, max-age=${getTTL(path)}`);

    newHeaders.set('X-Cache-Status', 'MISS');
    newHeaders.set('X-Worker', 'advanced-worker-cache-api');

    // Add security headers
    const securityHeaders = getSecurityHeaders(hostname);
    Object.entries(securityHeaders).forEach(([key, value]) => {
      newHeaders.set(key, value);
    });

    const cachedResponse = new Response(responseToCache.body, {
      status: responseToCache.status,
      headers: newHeaders
    });

    // Write to the edge cache without blocking the response. The previous
    // `await cache.put(...)` made every MISS pay the put latency before the
    // user got their HTML.
    ctx.waitUntil(
      cache.put(cacheKey, cachedResponse)
        .catch(err => console.error('Cache API write failed:', err))
    );

    const clientHeaders = new Headers(newHeaders);
    clientHeaders.set('Cache-Control', BROWSER_HTML_CACHE_CONTROL);
    return new Response(response.body, {
      status: response.status,
      headers: clientHeaders
    });
  }
  
  return response;
}

/**
 * Get security headers for all responses.
 *
 * Content-Security-Policy: stamped in from the repo-root `_headers` file at
 * build time (see CSP_FROM_HEADERS above and scripts/stamp_worker_manifest.py).
 * `_headers` remains the single source of truth — but Cloudflare Pages only
 * applies its rules to responses fetched via `env.ASSETS.fetch()`. Brand-new
 * `Response` objects returned by `_worker.js` (e.g. the KV-cached HTML path)
 * don't get `_headers` layered on, so the worker must emit CSP itself.
 * Validation lives in scripts/test_csp.py.
 *
 * Pass hostname to automatically add X-Robots-Tag: noindex on the Pages preview domain.
 */
function getSecurityHeaders(hostname = '') {
  const headers = {
    'X-Frame-Options': 'SAMEORIGIN',
    'X-Content-Type-Options': 'nosniff',
    'Strict-Transport-Security': 'max-age=63072000; includeSubDomains; preload',
    'Referrer-Policy': 'strict-origin-when-cross-origin',
    // Keep in sync with the Permissions-Policy line in _headers — the worker
    // emits headers for cache HITs, _headers covers direct ASSETS responses.
    'Permissions-Policy': 'geolocation=(), microphone=(), camera=(), payment=(), usb=(), magnetometer=(), gyroscope=()'
  };

  if (CSP_FROM_HEADERS) {
    headers['Content-Security-Policy'] = CSP_FROM_HEADERS;
  }

  // Prevent the Cloudflare Pages preview domain from appearing in search results
  if (hostname === 'jkcoukblog.pages.dev') {
    headers['X-Robots-Tag'] = 'noindex, nofollow';
  }

  return headers;
}

/**
 * Determine if path should be cached
 */
function shouldCache(path) {
  if (path.includes('/wp-admin') ||
      path.includes('/preview') ||
      path.startsWith('/api/') ||       // JSON post data for search
      path.startsWith('/markdown/') ||  // Raw markdown source files (#19)
      path.startsWith('/.well-known/') ||
      path === '/diagnostic' ||
      path === '/trace' ||
      path === '/test' ||
      path.match(/\.(js|css|png|jpg|jpeg|gif|ico|svg|woff|woff2|ttf|json|xml|txt|webp|avif|br|gz|webmanifest)$/)) {
    return false;
  }

  return true;
}

/**
 * Smart TTL based on URL pattern
 */
function getTTL(path) {
  // Homepage - 5 minutes
  if (path === '/' || path === '/index.html') {
    return 300;
  }

  // Recent posts - 15 minutes (this month or last month)
  const now = new Date(); // F: create Date once
  const currentYear = now.getFullYear();
  const currentMonth = now.getMonth() + 1; // 1-12
  const pathMatch = path.match(/^\/(\d{4})\/(\d{2})\//);
  if (pathMatch) {
    const year = parseInt(pathMatch[1]);
    const month = parseInt(pathMatch[2]);

    // Express "post age" in whole months to handle the January→December
    // boundary correctly.  When currentMonth=1, currentMonth-1 would be 0,
    // making month >= 0 always true (all posts "recent") — using the age
    // formula avoids that bug.
    const postAgeMonths = (currentYear - year) * 12 + (currentMonth - month);
    if (postAgeMonths <= 1) {
      return 900; // 15 minutes
    }
  }

  // Older content - 1 hour
  return 3600;
}

/**
 * Compute a weak ETag for an HTML body. SHA-1 hex of the bytes, prefixed
 * with W/ — the response may be served from KV cache, so the byte-for-byte
 * "strong" guarantee doesn't quite hold.
 *
 * NOTE: Cloudflare Pages strips the ETag header from text/html 200 responses
 * (it auto-generates its own per static asset, which collides). Empirically
 * verified — see PR #48. Pages does NOT strip ETag on 304 responses, so the
 * If-None-Match path still works for any client that captured the ETag
 * out-of-band. The primary revalidation mechanism Googlebot can actually
 * use here is If-Modified-Since against our Last-Modified header, which
 * Pages does NOT strip.
 */
async function computeETag(text) {
  const buf = new TextEncoder().encode(text);
  const hash = await crypto.subtle.digest('SHA-1', buf);
  const hex = Array.from(new Uint8Array(hash))
    .map(b => b.toString(16).padStart(2, '0'))
    .join('');
  return `W/"${hex}"`;
}

/**
 * Return true iff the request's If-None-Match header matches the given ETag.
 * Tolerates the weak-prefix and quoted/unquoted variants clients may send.
 */
function matchesIfNoneMatch(request, etag) {
  const header = request.headers.get('if-none-match');
  if (!header) return false;
  const normalize = s => s.replace(/^W\//, '').replace(/^"|"$/g, '');
  const wanted = normalize(etag);
  return header.split(',').some(t => normalize(t.trim()) === wanted);
}

/**
 * Return true iff the request's If-Modified-Since is at or after the
 * response's Last-Modified date. This is what Googlebot uses in practice
 * for HTML revalidation. Granularity is one second — the HTTP spec rounds
 * to whole-second precision for both headers.
 */
function matchesIfModifiedSince(request, lastModifiedHttpDate) {
  const header = request.headers.get('if-modified-since');
  if (!header) return false;
  const since = Date.parse(header);
  const lm = Date.parse(lastModifiedHttpDate);
  if (Number.isNaN(since) || Number.isNaN(lm)) return false;
  return Math.floor(lm / 1000) <= Math.floor(since / 1000);
}

// ── Plausible proxy ────────────────────────────────────────────────────────
// Upstream Plausible CE instance. Hostname-only; the proxy always targets
// /js/script.js and /api/event so there's no path templating.
const PLAUSIBLE_ORIGIN = 'https://plausible.jameskilby.cloud';

/**
 * Proxy GET /js/script.js → Plausible. Edge-cached so the VM only sees a
 * trickle of requests per PoP per hour.
 */
async function handlePlausibleScript(request) {
  const upstream = await fetch(`${PLAUSIBLE_ORIGIN}/js/script.js`, {
    method: 'GET',
    cf: { cacheEverything: true, cacheTtl: 3600 }
  });

  // Strip hop-by-hop headers; force a sane cache policy for the browser.
  const headers = new Headers();
  headers.set('Content-Type', upstream.headers.get('Content-Type') || 'application/javascript');
  headers.set('Cache-Control', 'public, max-age=86400, stale-while-revalidate=3600');
  headers.set('X-Worker', 'plausible-proxy');

  return new Response(upstream.body, { status: upstream.status, headers });
}

/**
 * Proxy POST /api/event → Plausible. Forwards the visitor IP (Plausible needs
 * it for GeoIP, unique-visitor hashing and datacenter-bot filtering) and the
 * User-Agent (needed for the same hash). Never cached.
 *
 * The IP goes in X-Plausible-IP, not just X-Forwarded-For: Plausible CE
 * checks x-plausible-ip first, then cf-connecting-ip, then x-forwarded-for
 * (lib/plausible_web/remote_ip.ex). PLAUSIBLE_ORIGIN is itself behind
 * Cloudflare, so this subrequest arrives with a cf-connecting-ip holding the
 * *Worker's* egress IP — with X-Forwarded-For alone, every visitor looked
 * like one US Cloudflare address (Plausible showed 99.9% US, collapsed
 * unique-visitor counts, and its bot filter couldn't see real IPs).
 */
async function handlePlausibleEvent(request) {
  const headers = new Headers();
  headers.set('Content-Type', request.headers.get('Content-Type') || 'application/json');
  const ua = request.headers.get('User-Agent');
  if (ua) headers.set('User-Agent', ua);
  const clientIp = request.headers.get('CF-Connecting-IP');
  if (clientIp) {
    headers.set('X-Plausible-IP', clientIp);
    headers.set('X-Forwarded-For', clientIp);
  }

  const upstream = await fetch(`${PLAUSIBLE_ORIGIN}/api/event`, {
    method: 'POST',
    headers,
    body: request.body
  });

  const respHeaders = new Headers();
  respHeaders.set('Cache-Control', 'no-store');
  respHeaders.set('X-Worker', 'plausible-proxy');
  const ct = upstream.headers.get('Content-Type');
  if (ct) respHeaders.set('Content-Type', ct);

  return new Response(upstream.body, { status: upstream.status, headers: respHeaders });
}
// ───────────────────────────────────────────────────────────────────────────

// ── VMware Cloud Sizer proxy ─────────────────────────────────────────────────
// Ported from VMCTMM's vmc_analyzer_server.py, which /vmc-analyzer/ used to
// call on http://127.0.0.1:8420 — unreachable from the hosted https page
// (Safari blocks it outright: "Load failed"). The official Sizer API is a
// partner API behind CSP OAuth, so the credential stays server-side: a
// Pages secret, never the browser.
//
// Access control is the owner only. Cloudflare Access protects
// /api/sizer/* (self-hosted app on jameskilby.co.uk/api/sizer); on top of
// that, every route verifies the Cf-Access-Jwt-Assertion header against the
// team's signing keys and the app's AUD tag, so if the Access app is
// missing or misconfigured these routes return 401 rather than run.
//
// Bindings (Pages → Settings → Variables and secrets):
//   VMC_CSP_API_TOKEN      secret  long-lived CSP API token
//   CF_ACCESS_TEAM_DOMAIN  var     e.g. "jameskilby" or "jameskilby.cloudflareaccess.com"
//   CF_ACCESS_AUD          var     the Access application's Audience (AUD) tag

const SIZER_CSP_TOKEN_URL = 'https://console.cloud.vmware.com/csp/gateway/am/api/auth/api-tokens/authorize';
const SIZER_BASE_URL = 'https://vmc.vmware.com/api/vmc-sizer/v5';
const SIZER_MAX_BODY_BYTES = 8 * 1024 * 1024;
const SIZER_MAX_VMS = 20000;
const SIZER_RETURN_TO = '/vmc-analyzer/#design';

// Per-isolate caches. An isolate can be recycled at any time; both are
// simply refetched when that happens.
const sizerTokenCache = { token: null, expiresAt: 0 };
const accessKeyCache = { keys: null, fetchedAt: 0, issuer: null };

function sizerJson(status, body) {
  return new Response(JSON.stringify(body), {
    status,
    headers: {
      'Content-Type': 'application/json; charset=utf-8',
      'Cache-Control': 'no-store',
      'X-Robots-Tag': 'noindex'
    }
  });
}

function accessIssuer(env) {
  const team = (env.CF_ACCESS_TEAM_DOMAIN || '').trim()
    .replace(/^https?:\/\//, '').replace(/\/+$/, '');
  if (!team) return null;
  return `https://${team.includes('.') ? team : `${team}.cloudflareaccess.com`}`;
}

function base64UrlToBytes(s) {
  const b64 = s.replace(/-/g, '+').replace(/_/g, '/').padEnd(Math.ceil(s.length / 4) * 4, '=');
  return Uint8Array.from(atob(b64), c => c.charCodeAt(0));
}

async function accessSigningKeys(issuer) {
  const fresh = accessKeyCache.keys && accessKeyCache.issuer === issuer
    && Date.now() - accessKeyCache.fetchedAt < 10 * 60 * 1000;
  if (!fresh) {
    const res = await fetch(`${issuer}/cdn-cgi/access/certs`);
    if (!res.ok) throw new Error(`Access certs HTTP ${res.status}`);
    accessKeyCache.keys = (await res.json()).keys || [];
    accessKeyCache.fetchedAt = Date.now();
    accessKeyCache.issuer = issuer;
  }
  return accessKeyCache.keys;
}

// Returns the verified JWT payload, or null. Never throws.
async function verifyAccessJwt(request, env) {
  const issuer = accessIssuer(env);
  const aud = (env.CF_ACCESS_AUD || '').trim();
  const jwt = request.headers.get('Cf-Access-Jwt-Assertion');
  if (!issuer || !aud || !jwt) return null;
  try {
    const [h, p, sig] = jwt.split('.');
    if (!h || !p || !sig) return null;
    const header = JSON.parse(new TextDecoder().decode(base64UrlToBytes(h)));
    const payload = JSON.parse(new TextDecoder().decode(base64UrlToBytes(p)));
    if (header.alg !== 'RS256') return null;
    const jwk = (await accessSigningKeys(issuer)).find(k => k.kid === header.kid);
    if (!jwk) return null;
    const key = await crypto.subtle.importKey(
      'jwk', jwk, { name: 'RSASSA-PKCS1-v1_5', hash: 'SHA-256' }, false, ['verify']);
    const ok = await crypto.subtle.verify(
      'RSASSA-PKCS1-v1_5', key, base64UrlToBytes(sig), new TextEncoder().encode(`${h}.${p}`));
    if (!ok) return null;
    const now = Math.floor(Date.now() / 1000);
    const auds = Array.isArray(payload.aud) ? payload.aud : [payload.aud];
    if (payload.iss !== issuer || !auds.includes(aud)) return null;
    if (typeof payload.exp !== 'number' || payload.exp <= now) return null;
    if (typeof payload.nbf === 'number' && payload.nbf > now + 60) return null;
    return payload;
  } catch (_) {
    return null;
  }
}

async function sizerAccessToken(apiToken) {
  if (sizerTokenCache.token && sizerTokenCache.expiresAt > Date.now()) {
    return sizerTokenCache.token;
  }
  const res = await fetch(SIZER_CSP_TOKEN_URL, {
    method: 'POST',
    headers: { 'Content-Type': 'application/x-www-form-urlencoded', 'Accept': 'application/json' },
    body: `refresh_token=${encodeURIComponent(apiToken)}`
  });
  const text = await res.text();
  if (!res.ok) throw new Error(`CSP token exchange failed (${res.status}): ${text.slice(0, 300)}`);
  let body;
  try { body = JSON.parse(text); } catch (_) { throw new Error('CSP token exchange returned non-JSON'); }
  if (!body.access_token) throw new Error('CSP token exchange returned no access_token');
  const expiresIn = Number(body.expires_in) || 1800;
  sizerTokenCache.token = body.access_token;
  // Refresh a minute early rather than racing an exact expiry.
  sizerTokenCache.expiresAt = Date.now() + Math.max(expiresIn - 60, 60) * 1000;
  return body.access_token;
}

// Verified 2026-08-27 against a real CSP token and the live
// /vmc-sizer/v5/recommendation endpoint (see vmc_analyzer_server.py):
// the top-level key is "workloadProfiles", sddcHostType takes
// I3EN/I4I/I7I_24XL/AUTO, vRam/vmdk are plain GiB, and "configurations"
// needs the full object — a partial one 500s with no useful message.
// MAZ (stretched) rejects AUTO storage preference, so it's vSAN_ONLY there.
const SIZER_HOST_TYPE_MAP = { auto: 'AUTO', i3en: 'I3EN', i4i: 'I4I', i7i: 'I7I_24XL' };

function buildSizerPayload(vms, hostType, stretched) {
  const apiHostType = SIZER_HOST_TYPE_MAP[String(hostType || 'auto').toLowerCase()] || 'AUTO';
  return {
    configurations: {
      cloudType: 'VMC_ON_AWS',
      computeOvercommitFactor: 4,
      cpuHeadroom: 0.15,
      hyperThreadingFactor: 1.25,
      memoryOvercommitFactor: 1.25,
      cpuUtilization: 0.3,
      memoryUtilization: 1.0,
      storageThresholdFactor: 0.8,
      compressionRatio: 1.25,
      dedupRatio: 1.5,
      ioAccessPattern: null,
      ioSize: null,
      ioRatio: null,
      totalIOPs: null,
      includeManagementVMs: true,
      fttFtmType: 'AUTO_AUTO',
      separateClusters: true,
      instanceSettingsList: null,
      vmOutlierLimits: { cpuLimit: 0.75, storageLimit: 0.5, memoryLimit: 0.75 },
      applianceSize: 'AUTO',
      addonsList: [],
      sddcHostType: apiHostType,
      clusterType: stretched ? 'MAZ' : 'SAZ'
    },
    workloadProfiles: [{
      profileName: 'default',
      separateCluster: true,
      isEnabled: true,
      workloadProfileType: 'GPW_GVM',
      storagePreference: stretched ? 'vSAN_ONLY' : 'AUTO',
      extStorageVendorType: stretched ? null : 'AUTO',
      vmList: vms.map((v, i) => ({
        vmId: String(i + 1),
        vmName: v.vm ?? 'unknown',
        vmState: v.power_state === 'on' ? 'RUNNING' : 'POWERED_OFF',
        vmComputeInfo: { vCpu: v.vcpu ?? 0, vCpuOverall: v.consumed_vcpu ?? 0 },
        vmMemoryInfo: { vRam: v.vram_gib || 0, vRamConsumed: v.consumed_vram_gib || 0 },
        vmStorageInfo: { vmdkTotal: v.provisioned_gib || 0, vmdkUsed: v.in_use_gib || 0 }
      }))
    }]
  };
}

async function handleSizer(request, env, path) {
  const user = await verifyAccessJwt(request, env);
  if (!user) {
    return sizerJson(401, {
      error: 'Sign-in required',
      signin: '/api/sizer/signin',
      // Names what's missing, never the values — helps set-up without
      // telling a stranger anything useful.
      accessConfigured: Boolean(accessIssuer(env) && (env.CF_ACCESS_AUD || '').trim())
    });
  }

  // Access makes you sign in to reach this; then it just goes back.
  if (path === '/api/sizer/signin' && request.method === 'GET') {
    return new Response(null, { status: 302, headers: { Location: SIZER_RETURN_TO, 'Cache-Control': 'no-store' } });
  }

  if (path === '/api/sizer/status' && request.method === 'GET') {
    // Never returns the token — only whether one is configured.
    return sizerJson(200, { configured: Boolean(env.VMC_CSP_API_TOKEN), user: user.email || null });
  }

  if (path === '/api/sizer/recommendation' && request.method === 'POST') {
    if (!env.VMC_CSP_API_TOKEN) {
      return sizerJson(400, { error: 'No CSP API token configured: set the VMC_CSP_API_TOKEN Pages secret, then redeploy.' });
    }
    const length = Number(request.headers.get('Content-Length') || 0);
    if (length > SIZER_MAX_BODY_BYTES) {
      return sizerJson(413, { error: `Request body over ${SIZER_MAX_BODY_BYTES / 1024 / 1024} MB.` });
    }
    let body;
    try {
      body = await request.json();
    } catch (err) {
      return sizerJson(400, { error: `Invalid JSON: ${err.message}` });
    }
    const vms = body && body.vms;
    if (!Array.isArray(vms) || vms.length === 0) {
      return sizerJson(400, { error: 'Expected a non-empty "vms" array.' });
    }
    if (vms.length > SIZER_MAX_VMS) {
      return sizerJson(413, { error: `Too many VMs (${vms.length}); the limit is ${SIZER_MAX_VMS}.` });
    }

    let accessToken;
    try {
      accessToken = await sizerAccessToken(env.VMC_CSP_API_TOKEN);
    } catch (err) {
      return sizerJson(502, { error: err.message });
    }

    const payload = buildSizerPayload(vms, body.hostType, Boolean(body.stretched));
    let upstream;
    try {
      upstream = await fetch(`${SIZER_BASE_URL}/recommendation`, {
        method: 'POST',
        headers: {
          'Authorization': `Bearer ${accessToken}`,
          'Content-Type': 'application/json',
          'Accept': 'application/json'
        },
        body: JSON.stringify(payload)
      });
    } catch (err) {
      return sizerJson(502, { error: `Could not reach the sizer API: ${err.message}` });
    }
    const raw = await upstream.text();
    let sizerResponse;
    try { sizerResponse = raw ? JSON.parse(raw) : {}; } catch (_) { sizerResponse = { error: raw.slice(0, 2000) }; }
    // Pass the upstream status through: a 400 means the payload mapping
    // needs adjusting, not that this proxy is broken.
    return sizerJson(upstream.status, { sizer_request: payload, sizer_response: sizerResponse });
  }

  return sizerJson(404, { error: 'Not found' });
}

// ── Homelab live power widget ────────────────────────────────────────────────
// Reuses the HTML_CACHE KV binding under a single `power:latest` key. Home
// Assistant POSTs the current whole-homelab wattage every ~30s; the worker
// appends it to a rolling history and re-PUTs with a 180s TTL. If HA stops
// pushing, the key expires and GET reports `stale`, so the widget can show
// "offline" instead of a frozen number. The write is gated by POWER_TOKEN
// (mirrors the PURGE_TOKEN pattern); the read is public and same-origin, so
// no CORS and no HA token ever reaches the browser.
const POWER_KEY = 'power:latest';
const POWER_TTL = 180;          // seconds — ~6 missed 30s pushes before stale
const POWER_HISTORY_MAX = 60;   // samples kept — ~30 min at one / 30s

/**
 * Store the latest homelab wattage. POST from Home Assistant, token-gated.
 * Body: { "w": <number watts> }. Timestamps are stamped server-side so the
 * widget never depends on HA's clock.
 */
async function handlePowerPost(request, env) {
  const token = request.headers.get('X-Power-Token');
  if (!env.POWER_TOKEN || token !== env.POWER_TOKEN) {
    return new Response('Forbidden', { status: 403, headers: { 'Cache-Control': 'no-store' } });
  }
  if (!env.HTML_CACHE) {
    return new Response('KV unavailable', { status: 503, headers: { 'Cache-Control': 'no-store' } });
  }

  let body;
  try {
    body = await request.json();
  } catch (_) {
    return new Response('Bad JSON body', { status: 400, headers: { 'Cache-Control': 'no-store' } });
  }
  const watts = Number(body.w);
  if (!Number.isFinite(watts) || watts < 0 || watts > 100000) {
    return new Response('Bad "w" value', { status: 400, headers: { 'Cache-Control': 'no-store' } });
  }

  const ts = new Date().toISOString();
  let history = [];
  try {
    const prev = await env.HTML_CACHE.get(POWER_KEY, { type: 'json' });
    if (prev && Array.isArray(prev.history)) history = prev.history;
  } catch (_) {
    // corrupt/absent previous value — start a fresh history
  }
  history.push({ t: ts, w: watts });
  if (history.length > POWER_HISTORY_MAX) {
    history = history.slice(history.length - POWER_HISTORY_MAX);
  }

  await env.HTML_CACHE.put(
    POWER_KEY,
    JSON.stringify({ w: watts, ts, history }),
    { expirationTtl: POWER_TTL }
  );

  return new Response(JSON.stringify({ ok: true, w: watts, ts }), {
    headers: { 'Content-Type': 'application/json', 'Cache-Control': 'no-store' }
  });
}

/**
 * Return the latest homelab wattage + rolling history for the blog widget.
 * Public, same-origin GET. Returns `{ ok:false, stale:true }` (still HTTP 200)
 * when there's no fresh reading, so the widget shows "offline" without errors.
 */
async function handlePowerGet(env) {
  const headers = {
    'Content-Type': 'application/json',
    // Short edge/browser cache — the widget polls every 30s and KV is only
    // eventually consistent, so 15s smooths load without feeling stale.
    'Cache-Control': 'public, max-age=15',
    'X-Robots-Tag': 'noindex'
  };
  if (!env.HTML_CACHE) {
    return new Response(JSON.stringify({ ok: false, stale: true }), { status: 200, headers });
  }
  const record = await env.HTML_CACHE.get(POWER_KEY, { type: 'json' });
  if (!record) {
    return new Response(JSON.stringify({ ok: false, stale: true }), { status: 200, headers });
  }
  return new Response(JSON.stringify({ ok: true, ...record }), { status: 200, headers });
}
// ───────────────────────────────────────────────────────────────────────────

/**
 * Handle selective cache purge — POST only (#18)
 */
async function handlePurge(request, env) {
  // Require POST — GET would be idempotent-safe but purge is destructive (#18)
  if (request.method !== 'POST') {
    return new Response('Method Not Allowed — use POST', {
      status: 405,
      headers: { Allow: 'POST' }
    });
  }

  const url = new URL(request.url);
  const purgeToken = request.headers.get('X-Purge-Token');

  if (!env.PURGE_TOKEN || purgeToken !== env.PURGE_TOKEN) {
    return new Response('Unauthorized', { status: 401 });
  }

  const all = url.searchParams.get('all');
  const path = url.searchParams.get('path');

  // Purge all: iterate the KV namespace and delete every cached HTML entry
  if (all === 'true') {
    let purgedCount = 0;
    const cache = caches.default;

    if (env.HTML_CACHE) {
      let cursor = undefined;
      do {
        const list = await env.HTML_CACHE.list({ cursor });
        const deletes = list.keys.map(async (key) => {
          await env.HTML_CACHE.delete(key.name);
          // Also clear corresponding Cache API entry
          if (key.name.startsWith('html:')) {
            const cachePath = key.name.slice(5); // strip "html:" prefix
            await cache.delete(new Request(`${url.origin}${cachePath}`));
          }
        });
        await Promise.all(deletes);
        purgedCount += list.keys.length;
        cursor = list.list_complete ? undefined : list.cursor;
      } while (cursor);
    }

    return new Response(JSON.stringify({
      success: true,
      purged: 'all',
      count: purgedCount,
      timestamp: new Date().toISOString()
    }), {
      headers: { 'Content-Type': 'application/json' }
    });
  }

  if (!path) {
    return new Response('Missing path or all parameter', { status: 400 });
  }

  // Delete from KV if available
  if (env.HTML_CACHE) {
    const cacheKey = `html:${path}`;
    await env.HTML_CACHE.delete(cacheKey);
  }

  // Also clear from Cache API
  const cache = caches.default;
  const cacheKey = new Request(`${url.origin}${path}`); // use request origin, not hardcoded domain
  await cache.delete(cacheKey);

  return new Response(JSON.stringify({
    success: true,
    purged: path,
    timestamp: new Date().toISOString()
  }), {
    headers: { 'Content-Type': 'application/json' }
  });
}

/**
 * Handle diagnostic endpoint — gated by PURGE_TOKEN (#17)
 */
async function handleDiagnostic(request, env) {
  const token = request.headers.get('X-Purge-Token');
  if (!env.PURGE_TOKEN || token !== env.PURGE_TOKEN) {
    return new Response('Unauthorized', { status: 401 });
  }

  const diagnostics = {
    timestamp: new Date().toISOString(),
    url: request.url,
    method: request.method,
    mode: 'advanced-worker',
    bindings: {
      HTML_CACHE: env.HTML_CACHE ? 'BOUND' : 'NOT BOUND',
      SEARCH_INDEX: env.SEARCH_INDEX ? 'BOUND' : 'NOT BOUND',
      PURGE_TOKEN: env.PURGE_TOKEN ? 'SET' : 'NOT SET',
      ASSETS: env.ASSETS ? 'BOUND' : 'NOT BOUND'
    },
    cache_api: typeof caches !== 'undefined' ? 'AVAILABLE' : 'NOT AVAILABLE'
  };
  
  // Try to test KV if bound
  if (env.HTML_CACHE) {
    try {
      const testKey = 'diagnostic:test';
      const testValue = 'test-value';
      
      await env.HTML_CACHE.put(testKey, testValue, { expirationTtl: 60 });
      const retrieved = await env.HTML_CACHE.get(testKey);
      
      diagnostics.kv_test = {
        status: retrieved === testValue ? 'WORKING' : 'FAILED',
        written: testValue,
        retrieved: retrieved
      };
      
      await env.HTML_CACHE.delete(testKey);
    } catch (error) {
      diagnostics.kv_test = {
        status: 'ERROR',
        error: error.message
      };
    }
  }
  
  return new Response(JSON.stringify(diagnostics, null, 2), {
    headers: {
      'Content-Type': 'application/json',
      'X-Diagnostic': 'SUCCESS',
      'X-Worker-Mode': 'advanced',
      'Cache-Control': 'no-store'
    }
  });
}

/**
 * Handle trace endpoint — gated by PURGE_TOKEN (#17)
 */
async function handleTrace(request, env) {
  const token = request.headers.get('X-Purge-Token');
  if (!env.PURGE_TOKEN || token !== env.PURGE_TOKEN) {
    return new Response('Unauthorized', { status: 401 });
  }

  const url = new URL(request.url);
  const testPath = url.searchParams.get('path') || '/';
  
  const trace = {
    test_path: testPath,
    method: 'GET',
    mode: 'advanced-worker',
    should_cache: shouldCache(testPath),
    ttl: getTTL(testPath),
    checks: {
      has_wp_admin: testPath.includes('/wp-admin'),
      has_preview: testPath.includes('/preview'),
      starts_with_api: testPath.startsWith('/api/'),
      starts_with_well_known: testPath.startsWith('/.well-known/'),
      has_file_extension: testPath.match(/\.(js|css|png|jpg|jpeg|gif|ico|svg|woff|woff2|ttf|json|xml|txt|webp|avif|br|gz)$/) !== null
    },
    kv_status: env.HTML_CACHE ? 'BOUND' : 'NOT BOUND',
    middleware_decision: null
  };
  
  if (trace.should_cache) {
    if (env.HTML_CACHE) {
      trace.middleware_decision = 'Would use KV cache (handleKVCache)';
    } else {
      trace.middleware_decision = 'Would use Cache API (handleCacheAPI)';
    }
  } else {
    trace.middleware_decision = 'Would skip caching (serve from ASSETS)';
  }
  
  return new Response(JSON.stringify(trace, null, 2), {
    headers: {
      'Content-Type': 'application/json',
      'X-Trace': 'SUCCESS',
      'X-Worker-Mode': 'advanced',
      'Cache-Control': 'no-store'
    }
  });
}
