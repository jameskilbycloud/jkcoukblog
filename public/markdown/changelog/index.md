---
title: "Changelog - James Kilby"
description: "Site improvements, deployments, and performance metrics for James Kilby's technical blog."
author: James Kilby
url: https://jameskilby.co.uk/changelog/
---

[← Back to Home](https://jameskilby.co.uk/)

# 📋 Changelog

Site improvements, deployments, and performance metrics

[ ![Quality Checks workflow status](https://github.com/jameskilbycloud/jkcoukblog/actions/workflows/quality-checks.yml/badge.svg) ](https://github.com/jameskilbycloud/jkcoukblog/actions/workflows/quality-checks.yml)

### Total Deployments

1292

Git commits

### Repository Age

428

Days active

### Contributors

5

Active contributors

### Last Deployment

2026-12-05

08:29:00

## 🚀 Lighthouse Performance Scores

Last checked: 2026-12-05 00:44:42 UTC

97 

Performance

96 

Accessibility

100 

Best Practices

100 

SEO

## Recent Changes

2026-12-05 4c71398Fix

fix: don't carry over image derivatives whose original was deleted (#255)

2026-12-05 d13a184Fix

fix: stop injecting unrelated orphan links mid-intro (#254)

The orphan internal-link pass fell back to the newest post overall when an

  

2026-12-04 2d258bdOther

chore(deps): Bump fonttools from 4.68.0 to 4.69.1 (#253)

Bumps [fonttools](https://github.com/fonttools/fonttools) from 4.68.0 to 4.69.1.

  

2026-11-25 9d4e598Other

chore(deps-dev): Bump ruff from 0.17.5 to 0.17.6 (#251)

Bumps [ruff](https://github.com/astral-sh/ruff) from 0.17.5 to 0.17.6.

2026-11-25 6f15dcaOther

chore(deps): Bump slackapi/slack-github-action from 4.0.0 to 4.1.0 (#250)

Bumps [slackapi/slack-github-action](https://github.com/slackapi/slack-github-action) from 4.0.0 to 4.1.0.

2026-11-25 1c9fe4aOther

chore(deps): Bump pyyaml from 6.0.3 to 6.0.4 (#252)

Bumps [pyyaml](https://github.com/yaml/pyyaml) from 6.0.3 to 6.0.4.

  

2026-11-20 84945dfFix

fix: strip WP sourceURL comments from extracted CSS before inlining (#249)

The deploy failed the new content-leak gate on 53 pages. WordPress block

2026-11-20 5a45ed5Other

feat: strip WordPress leftovers and gate the build on content leaks (#248)

* fix: always strip the Kadence "WordPress Theme by" footer credit

2026-11-20 5728534Other

chore(deps-dev): Bump ruff from 0.17.4 to 0.17.5 (#246)

Bumps [ruff](https://github.com/astral-sh/ruff) from 0.17.4 to 0.17.5.

2026-11-20 9915fb5Other

chore(deps): Bump playwright from 1.65.1 to 1.65.2 (#247)

Bumps [playwright](https://github.com/microsoft/playwright-python) from 1.65.1 to 1.65.2.

  

2026-11-17 481fbe1Fix

fix(a11y): give the search input an accessible name (#245)

The search input had only a placeholder, so screen readers announced it

  

2026-11-16 187c932Docs

chore(crux): write make crux output to data/ like the weekly workflow (#244)

make crux wrote docs/seo-audit-2026-06/crux-latest.json, an untracked

2026-11-16 aaacb85Fix

fix(comments): point Utterances at the repo's current name (#243)

Utterances finds each page's comment issue with the GitHub search API,

2026-11-16 37a8baeFix

docs: correct stale and wrong statements across the docs (#242)

Checked each doc against the code, the workflows and the live site.

2026-11-16 2d36ca1Other

feat(images): give a full re-encode the time it needs (#240)

A deploy with reencode_images=true re-encodes all ~4,300 images. On

2026-11-16 e8d262bFix

fix(ci): save the incremental build cache only after a successful publish (#241)

The cache was saved straight after generation. A run that then failed

2026-11-16 d7d0913Fix

fix: related-posts carousel collapsed and arrows blank; block deploy on UI regressions (#239)

#236 stripped the theme's Splide init, which was what added

  

2026-11-13 46964e8Other

perf: cut ~70 KB from the homepage's mobile LCP path (font subset + head order) (#238)

* perf(fonts): subset Space Grotesk 400, the preloaded body font

2026-11-13 d94c184Feature

docs(seo): add 2026-11-12 site + SEO audit, track email obfuscation toggle (#237)

Delta audit against the October reports, using fresh Search Console

2026-11-13 5a72404Fix

fix(perf): stop loading Splide twice on post pages (#236)

WordPress now ships the Kadence theme's own Splide (kad-splide-js), its

  

2026-11-12 38d3e6fOther

feat(vmc-analyzer): move the Sizer proxy into the site Worker, owner-only via Cloudflare Access (#235)

* feat(vmc-analyzer): move the Sizer proxy into the site Worker, owner-only via Cloudflare Access

2026-11-12 2598972Other

feat(vmc-analyzer): use the site's theme (#234)

/vmc-analyzer/ was styled with VMware's Clarity design system: slate-blue,

2026-11-12 b891825Other

ci: move the six longest deploy steps into scripts/ci/ (#231)

deploy-static-site.yml carried ~900 lines of inline shell that nothing

2026-11-12 5aa2428Other

perf(css): match critical CSS against the DOM; place it per sheet (#232)

* perf(css): inline small WP sheets before extracting critical CSS

2026-11-12 0df7f8fFeature

fix: count real deploys, use the new repo name, give /vmc-analyzer/ an h1 (#233)

Homepage "deploys/mo"

2026-11-12 b1126d0Other

ci: real full image re-encode, one <picture> pass, drop unused image deps (#229)

force-full-deploy.yml

2026-11-12 5d437d8Fix

fix(ci): Playwright smoke tests ran on no deploy — pin it and stop skipping silently (#228)

The runners moved to Ubuntu 26.04. The step only installed Playwright when

2026-11-12 8e723abFix

docs: make the documentation match the code; fix three make/changelog bugs (#227)

* docs: one TODO list, group current SEO evidence, archive superseded audits

2026-11-12 61964b1Other

chore(deps-dev): Bump pytest from 9.1.1 to 9.2.0 (#222)

Bumps [pytest](https://github.com/pytest-dev/pytest) from 9.1.1 to 9.2.0.

2026-11-12 7a657bbOther

ci: publish the built site to a site branch instead of committing public/ to main (#226)

public/ was committed to main on every deploy, so 1.4 GB of the repo's 2 GB

Page generated: 2026-12-05 09:24:26 UTC  
Changelog powered by Git history and Lighthouse CI