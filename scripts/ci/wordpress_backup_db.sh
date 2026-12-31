#!/usr/bin/env bash
# Dump the WordPress database over SSH and save it gzipped to $OUT_FILE.
#
# Run by the "Dump the database" step of .github/workflows/wordpress-backup.yml,
# which supplies the environment:
#   WP_SSH_HOST, WP_SSH_USER   the Docker host WordPress runs on
#   WP_SSH_KEY                 private key the runner logs in with
#   WP_SSH_KNOWN_HOSTS         that host's line(s) from `ssh-keyscan <host>`;
#                              the host key is checked, never auto-accepted
#   WP_DB_CONTAINER            the MariaDB/MySQL container's name
#   OUT_FILE                   where to write database.sql.gz
#
# The dump runs inside the database container with the credentials the
# container was started with (MARIADB_* or MYSQL_* env), and streams back over
# SSH, so nothing is left behind on the host. Fails if the dump is empty,
# truncated (no "Dump completed" trailer) or not valid gzip.
set -euo pipefail

missing=()
for v in WP_SSH_HOST WP_SSH_USER WP_SSH_KEY WP_SSH_KNOWN_HOSTS WP_DB_CONTAINER OUT_FILE; do
  [ -n "${!v:-}" ] || missing+=("$v")
done
if [ ${#missing[@]} -gt 0 ]; then
  echo "::error::Database backup is not configured. Missing: ${missing[*]}"
  exit 1
fi

ssh_dir=$(mktemp -d)
trap 'rm -rf "$ssh_dir"' EXIT
printf '%s\n' "$WP_SSH_KEY" > "$ssh_dir/key"
printf '%s\n' "$WP_SSH_KNOWN_HOSTS" > "$ssh_dir/known_hosts"
chmod 600 "$ssh_dir/key"

# Runs in the container's shell, so the container's own env supplies the
# password and database name. Single quotes: nothing expands on the runner.
# One line (joined with ;) so the %q quoting below stays plain backslash
# escapes that any POSIX login shell on the host accepts.
# shellcheck disable=SC2016
remote_dump='dump=$(command -v mariadb-dump || command -v mysqldump) || { echo "no mariadb-dump/mysqldump in container" >&2; exit 1; }; '\
'db="${MARIADB_DATABASE:-${MYSQL_DATABASE:-}}"; '\
'pw="${MARIADB_ROOT_PASSWORD:-${MYSQL_ROOT_PASSWORD:-}}"; '\
'[ -n "$db" ] && [ -n "$pw" ] || { echo "MARIADB_/MYSQL_ DATABASE and ROOT_PASSWORD not set in container" >&2; exit 1; }; '\
'MYSQL_PWD="$pw" exec "$dump" -uroot --single-transaction --routines --triggers --add-drop-table --databases "$db"'

mkdir -p "$(dirname "$OUT_FILE")"
ssh -i "$ssh_dir/key" \
    -o UserKnownHostsFile="$ssh_dir/known_hosts" \
    -o StrictHostKeyChecking=yes \
    -o BatchMode=yes \
    -o ConnectTimeout=30 \
    "${WP_SSH_USER}@${WP_SSH_HOST}" \
    "docker exec -i $(printf '%q' "$WP_DB_CONTAINER") sh -c $(printf '%q' "$remote_dump")" \
  | gzip -9 > "$OUT_FILE"

gzip -t "$OUT_FILE"
trailer=$(gzip -dc "$OUT_FILE" | tail -n 5)
if [[ "$trailer" != *'Dump completed'* ]]; then
  echo "::error::Database dump is incomplete (no 'Dump completed' trailer)"
  exit 1
fi
echo "Database dump saved: $(du -h "$OUT_FILE" | cut -f1)"
