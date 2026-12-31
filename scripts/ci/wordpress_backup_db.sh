#!/usr/bin/env bash
# Dump the WordPress database over SSH and save it gzipped to $OUT_FILE.
#
# Run by the "Dump the database" step of .github/workflows/wordpress-backup.yml,
# which supplies the environment:
#   WP_SSH_HOST          the Docker host the database runs on (required)
#   WP_SSH_USER          optional; default is the runner's own SSH config/user
#   WP_SSH_KEY + WP_SSH_KNOWN_HOSTS
#                        optional pair. Unset: the runner's existing SSH login
#                        is used (its keys and ~/.ssh/known_hosts). Set: that
#                        private key and those `ssh-keyscan <host>` lines.
#                        Either way the host key is checked, never auto-accepted.
#   WP_DB_CONTAINER      optional; default is the one running container whose
#                        image is mariadb or mysql (fails if none or several)
#   OUT_FILE             where to write database.sql.gz (required)
#
# The dump runs inside the database container with the credentials the
# container was started with (MARIADB_* or MYSQL_* env), and streams back over
# SSH, so nothing is left behind on the host. Fails if the dump is empty,
# truncated (no "Dump completed" trailer) or not valid gzip.
set -euo pipefail

missing=()
for v in WP_SSH_HOST OUT_FILE; do
  [ -n "${!v:-}" ] || missing+=("$v")
done
if [ ${#missing[@]} -gt 0 ]; then
  echo "::error::Database backup is not configured. Missing: ${missing[*]}"
  exit 1
fi
has_key=$([ -n "${WP_SSH_KEY:-}" ] && echo 1 || echo 0)
has_hosts=$([ -n "${WP_SSH_KNOWN_HOSTS:-}" ] && echo 1 || echo 0)
if [ "$has_key" != "$has_hosts" ]; then
  echo "::error::Set both WP_SSH_KEY and WP_SSH_KNOWN_HOSTS, or neither (to use the runner's own SSH login)"
  exit 1
fi

ssh_opts=(-o StrictHostKeyChecking=yes -o BatchMode=yes -o ConnectTimeout=30)
ssh_dir=$(mktemp -d)
trap 'rm -rf "$ssh_dir"' EXIT
if [ -n "${WP_SSH_KEY:-}" ]; then
  printf '%s\n' "$WP_SSH_KEY" > "$ssh_dir/key"
  printf '%s\n' "$WP_SSH_KNOWN_HOSTS" > "$ssh_dir/known_hosts"
  chmod 600 "$ssh_dir/key"
  ssh_opts+=(-i "$ssh_dir/key" -o IdentitiesOnly=yes -o UserKnownHostsFile="$ssh_dir/known_hosts")
fi
target="$WP_SSH_HOST"
[ -z "${WP_SSH_USER:-}" ] || target="${WP_SSH_USER}@${WP_SSH_HOST}"

remote() { ssh "${ssh_opts[@]}" "$target" "$@"; }

container="${WP_DB_CONTAINER:-}"
if [ -z "$container" ]; then
  candidates=$(remote "docker ps --format '{{.Names}} {{.Image}}'" \
    | awk 'tolower($2) ~ /(^|\/)(mariadb|mysql)(:|$)/ {print $1}')
  count=$(printf '%s' "$candidates" | grep -c . || true)
  if [ "$count" -ne 1 ]; then
    echo "::error::Found ${count} running MariaDB/MySQL containers on ${WP_SSH_HOST}${candidates:+: $(echo "$candidates" | tr '\n' ' ')}. Set WP_DB_CONTAINER."
    exit 1
  fi
  container="$candidates"
  echo "Database container: $container"
fi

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
remote "docker exec -i $(printf '%q' "$container") sh -c $(printf '%q' "$remote_dump")" \
  | gzip -9 > "$OUT_FILE"

gzip -t "$OUT_FILE"
trailer=$(gzip -dc "$OUT_FILE" | tail -n 5)
if [[ "$trailer" != *'Dump completed'* ]]; then
  echo "::error::Database dump is incomplete (no 'Dump completed' trailer)"
  exit 1
fi
echo "Database dump saved: $(du -h "$OUT_FILE" | cut -f1)"
