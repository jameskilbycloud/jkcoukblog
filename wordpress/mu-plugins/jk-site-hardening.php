<?php
/**
 * Plugin Name: JK site hardening
 * Description: Server-side settings for the private WordPress source of the static site. Installed as a must-use plugin (wp-content/mu-plugins/), so it can't be switched off from the admin.
 *
 * The published site is static (see the repo README); WordPress is only the
 * authoring CMS. Comments on the public site are Utterances, so WordPress
 * comments, pingbacks and XML-RPC have no use and are only attack surface.
 */

defined( 'ABSPATH' ) || exit;

// XML-RPC: nothing uses it (the pipeline reads the REST API with an
// application password). Disable it and drop the header that advertises it.
add_filter( 'xmlrpc_enabled', '__return_false' );
add_filter( 'xmlrpc_methods', static function () {
	return array();
} );
add_filter( 'wp_headers', static function ( $headers ) {
	unset( $headers['X-Pingback'] );
	return $headers;
} );

// Comments and pingbacks stay closed, whatever an individual post says.
add_filter( 'comments_open', '__return_false', 20 );
add_filter( 'pings_open', '__return_false', 20 );

// <head> output the static site has no use for: the build strips it from
// every page (wordpress_cleanup.py) and validate_content_leaks.py fails a
// deploy if it gets through, so stop WordPress emitting it in the first place.
add_action( 'init', static function () {
	// Emoji detection script and styles (front end only; the admin keeps them).
	remove_action( 'wp_head', 'print_emoji_detection_script', 7 );
	remove_action( 'wp_print_styles', 'print_emoji_styles' );
	remove_action( 'wp_enqueue_scripts', 'wp_enqueue_emoji_styles' );
	remove_filter( 'the_content_feed', 'wp_staticize_emoji' );
	remove_filter( 'comment_text_rss', 'wp_staticize_emoji' );
	remove_filter( 'wp_mail', 'wp_staticize_emoji_for_email' );
	add_filter( 'emoji_svg_url', '__return_false' );

	// Discovery links: oEmbed (points at /wp-json/oembed/), RSD/EditURI
	// (XML-RPC, which is off), the ?p=ID shortlink and the generator tag.
	remove_action( 'wp_head', 'wp_oembed_add_discovery_links' );
	remove_action( 'wp_head', 'rsd_link' );
	remove_action( 'wp_head', 'wp_shortlink_wp_head' );
	remove_action( 'template_redirect', 'wp_shortlink_header', 11 );
	remove_action( 'wp_head', 'wp_generator' );
} );
add_filter( 'the_generator', '__return_empty_string' );

// Keep the last 20 revisions per post instead of all of them. Older ones are
// pruned the next time a post is saved. (scripts/bootstrap_content_dates.py
// reads revisions, but its seed, data/content-dates-seed.json, already exists.)
add_filter( 'wp_revisions_to_keep', static function () {
	return 20;
} );
