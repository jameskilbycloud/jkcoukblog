# WordPress source: server-side settings

Changes made on the WordPress host itself (Docker container `wordpress`),
recorded here because they live outside this repo's
pipeline. Applied 2026-12-26 with WP-CLI (`wordpress:cli` image, run with
`--volumes-from wordpress --network container:wordpress` and the container's
`WORDPRESS_*` env).

| Change | Where | Undo |
|--------|-------|------|
| XML-RPC off, comments/pings forced closed, revisions capped at 20; no emoji script/styles, oEmbed discovery, RSD, shortlink or generator tag in `<head>` (added 2026-12-26) | `wp-content/mu-plugins/jk-site-hardening.php` (copy: [`mu-plugins/`](mu-plugins/jk-site-hardening.php)) | delete the file |
| `xmlrpc.php` denied at Apache | `.htaccess`, block above `# BEGIN WordPress` | restore the dated `.htaccess.bak-*` beside it |
| New posts default to pings closed | `wp option update default_ping_status closed`, `default_pingback_flag 0` (were `open`, `1`) | set them back |
| Comments/pings closed on all 72 posts/pages that had them open | REST, per post | — |
| Kadence footer credit removed | `wp theme mod set footer_html_content "{copyright} {year} {site-title}"` (was the theme default) | `wp theme mod remove footer_html_content` |
| Author URL slug changed to `james-kilby` | `wp user update 1 --user_nicename=james-kilby` | set it back |

To update the mu-plugin, edit the copy here and write it to
`/var/www/html/wp-content/mu-plugins/` in the container (owner `www-data`).
