#!/usr/bin/env bash
# Upload the backup archive to an S3 bucket on TrueNAS and check it
# arrived intact.
#
# Run by the "Upload to S3 on TrueNAS" step of .github/workflows/wordpress-backup.yml,
# which supplies the environment:
#   S3_ENDPOINT        e.g. https://truenas.example.lan:9000 (no trailing slash)
#   S3_BUCKET          bucket name; create it first, with a lifecycle rule
#                      for retention (e.g. expire objects after 180 days)
#   S3_ACCESS_KEY / S3_SECRET_KEY   a key limited to that bucket
#   S3_REGION          optional, default us-east-1 (the usual default for self-hosted S3)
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
sha256=$(sha256sum "$ARCHIVE" | cut -d' ' -f1)
size=$(stat -c %s "$ARCHIVE")

# Credentials go through a config file so they never appear in the process list.
auth=$(mktemp)
trap 'rm -f "$auth"' EXIT
chmod 600 "$auth"
printf 'user = "%s:%s"\n' "$S3_ACCESS_KEY" "$S3_SECRET_KEY" > "$auth"

curl --fail-with-body --silent --show-error \
     --retry 3 --retry-all-errors \
     --aws-sigv4 "$sigv4" -K "$auth" \
     -H "x-amz-content-sha256: ${sha256}" \
     -H "x-amz-meta-sha256: ${sha256}" \
     -T "$ARCHIVE" "$url" > /dev/null

remote_size=$(curl --fail --silent --show-error --head \
     --aws-sigv4 "$sigv4" -K "$auth" "$url" \
  | tr -d '\r' | awk -F': ' 'tolower($1)=="content-length"{print $2}')

if [ "$remote_size" != "$size" ]; then
  echo "::error::Upload check failed: local ${size} bytes, S3 reports '${remote_size}'"
  exit 1
fi
echo "Uploaded ${key} (${size} bytes, sha256 ${sha256}) to ${S3_BUCKET}"
