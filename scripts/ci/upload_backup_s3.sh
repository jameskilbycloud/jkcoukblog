#!/usr/bin/env bash
# Upload the backup archive to an S3 bucket on TrueNAS and check it
# arrived intact.
#
# Run by the "Upload to S3 on TrueNAS" step of .github/workflows/wordpress-backup.yml,
# which supplies the environment:
#   S3_ENDPOINT        e.g. https://truenas.example.lan:9000 (no trailing slash)
#   S3_BUCKET          bucket name; create it first. TrueNAS's S3 has no
#                      lifecycle rules, so retention (365 days) is applied
#                      outside this repo; see wordpress-backup.yml
#   S3_ACCESS_KEY / S3_SECRET_KEY   a key limited to that bucket
#   S3_REGION          optional, default us-east-1 (the usual default for self-hosted S3)
#   S3_TLS_PINNED_PUBKEY  optional, "sha256//<base64>": for an endpoint with a
#                      self-signed certificate (TrueNAS's default is issued to
#                      "localhost"). The CA/hostname check is skipped and the
#                      server's public key must match this pin instead, so
#                      TLS still can't be intercepted. Get it with:
#                        openssl s_client -connect HOST:PORT </dev/null 2>/dev/null \
#                          | openssl x509 -pubkey -noout | openssl pkey -pubin -outform der \
#                          | openssl dgst -sha256 -binary | base64
#   ARCHIVE            the file to upload
#
# Uses curl's built-in SigV4 signing (curl >= 7.75), so the runner needs no
# AWS CLI. Path-style URLs (endpoint/bucket/key), which self-hosted S3 serves by default.
set -euo pipefail

missing=()
for v in S3_ENDPOINT S3_BUCKET S3_ACCESS_KEY S3_SECRET_KEY ARCHIVE; do
  [ -n "${!v:-}" ] || missing+=("$v")
done
if [ ${#missing[@]} -gt 0 ]; then
  echo "::error::S3 upload is not configured. Missing: ${missing[*]}"
  exit 1
fi

region="${S3_REGION:-us-east-1}"
key="wordpress/$(basename "$ARCHIVE")"
url="${S3_ENDPOINT%/}/${S3_BUCKET}/${key}"
sigv4="aws:amz:${region}:s3"
tls=()
if [ -n "${S3_TLS_PINNED_PUBKEY:-}" ]; then
  tls=(--insecure --pinnedpubkey "$S3_TLS_PINNED_PUBKEY")
fi
sha256=$(sha256sum "$ARCHIVE" | cut -d' ' -f1)
size=$(stat -c %s "$ARCHIVE")

# Credentials go through a config file so they never appear in the process list.
auth=$(mktemp)
trap 'rm -f "$auth"' EXIT
chmod 600 "$auth"
printf 'user = "%s:%s"\n' "$S3_ACCESS_KEY" "$S3_SECRET_KEY" > "$auth"

curl --fail-with-body --silent --show-error "${tls[@]}" \
     --retry 3 --retry-all-errors \
     --aws-sigv4 "$sigv4" -K "$auth" \
     -H "x-amz-content-sha256: ${sha256}" \
     -H "x-amz-meta-sha256: ${sha256}" \
     -T "$ARCHIVE" "$url" > /dev/null

remote_size=$(curl --fail --silent --show-error --head "${tls[@]}" \
     --aws-sigv4 "$sigv4" -K "$auth" "$url" \
  | tr -d '\r' | awk -F': ' 'tolower($1)=="content-length"{print $2}')

if [ "$remote_size" != "$size" ]; then
  echo "::error::Upload check failed: local ${size} bytes, S3 reports '${remote_size}'"
  exit 1
fi
echo "Uploaded ${key} (${size} bytes, sha256 ${sha256}) to ${S3_BUCKET}"
