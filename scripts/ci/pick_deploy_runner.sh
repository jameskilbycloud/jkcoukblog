#!/usr/bin/env bash
# Choose the self-hosted runner for a deploy: the Mac when it's online and
# idle, else Linux. Writes `labels` (a JSON array for runs-on) to
# $GITHUB_OUTPUT and never fails: any problem means Linux.
#
# Env:
#   REQUESTED  auto | macOS | Linux (workflow_dispatch input; default auto)
#   GH_TOKEN   token with Administration: read on REPO (may be empty)
#   REPO       owner/name
#   RUNNERS_JSON  test hook: a runners API response to use instead of calling gh
set -uo pipefail

MAC='["self-hosted","macOS"]'
LINUX='["self-hosted","Linux"]'

choose() {  # labels name reason
  echo "labels=$1" >> "${GITHUB_OUTPUT:-/dev/null}"
  echo "🏃 Deploy runner: $2 ($3)"
  [ -n "${GITHUB_STEP_SUMMARY:-}" ] && echo "🏃 Deploy runner: **$2** ($3)" >> "$GITHUB_STEP_SUMMARY"
  exit 0
}

case "${REQUESTED:-auto}" in
  macOS) choose "$MAC" macOS "requested" ;;
  Linux) choose "$LINUX" Linux "requested" ;;
esac

if [ -n "${RUNNERS_JSON:-}" ]; then
  RUNNERS=$RUNNERS_JSON
elif [ -z "${GH_TOKEN:-}" ]; then
  choose "$LINUX" Linux "RUNNER_STATUS_TOKEN not set"
elif ! RUNNERS=$(gh api "repos/$REPO/actions/runners?per_page=100" 2>&1); then
  choose "$LINUX" Linux "couldn't list runners: $(echo "$RUNNERS" | head -c 200)"
fi

# Count runners with label $1 in state $2: idle (online, not busy) or online.
count() {
  jq -r --arg os "$1" --arg want "$2" '
    [.runners[]?
     | select(any(.labels[]?; .name == $os))
     | select(.status == "online")
     | select($want == "online" or .busy == false)] | length' <<< "$RUNNERS" 2>/dev/null || echo 0
}

if [ "$(count macOS idle)" -gt 0 ]; then
  choose "$MAC" macOS "online and idle"
elif [ "$(count Linux online)" -gt 0 ]; then
  choose "$LINUX" Linux "Mac busy or offline"
elif [ "$(count macOS online)" -gt 0 ]; then
  choose "$MAC" macOS "Linux offline; queued behind the Mac's current job"
fi
choose "$LINUX" Linux "no runner online; queued for Linux"
