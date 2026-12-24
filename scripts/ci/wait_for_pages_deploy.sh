#!/usr/bin/env bash
# Wait until Cloudflare Pages has deployed the site commit this run pushed.
#
# Run by the "Wait for the Cloudflare Pages deployment" step of
# .github/workflows/deploy-static-site.yml, before every post-deploy step
# that needs the new pages live (KV purge, edge purge, IndexNow). It used to
# live inside the KV-purge script, and IndexNow kept its own polling loop
# because that script could exit before waiting.
#
# Never fails the job: on timeout it prints what the API returned and moves
# on after a safety buffer, as before. Writes `status` (success, failure,
# canceled, timeout, unknown or skipped) to $GITHUB_OUTPUT; the later
# steps don't run when the deployment failed or was canceled.
set -e   # same as a default Actions run: step (bash -e)

if [ -z "$PUSHED_SHA" ]; then
  echo "ℹ️  Nothing was published this run — no deployment to wait for."
  echo "status=skipped" >> "$GITHUB_OUTPUT"
  exit 0
fi

if [ -n "$CLOUDFLARE_API_TOKEN" ] && [ -n "$CLOUDFLARE_ACCOUNT_ID" ]; then
  echo "⏳ Waiting for Cloudflare Pages deployment of ${PUSHED_SHA:0:7} to complete..."
  # 5s poll, same 180s ceiling. The deployment consistently becomes
  # ready between the 3rd and 4th poll, so a 10s interval spent up to
  # 9s per deploy waiting on a state that had already changed — 33s of
  # the step's 49s on the 2026-08-09 17:34 run. Halving the interval
  # keeps the same worst case and returns most of that.
  MAX_ATTEMPTS=36   # 36 × 5s = 180s max
  ATTEMPT=0
  DEPLOY_STATUS="pending"
  DEPLOY_RESP=""
  while [ $ATTEMPT -lt $MAX_ATTEMPTS ]; do
    DEPLOY_RESP=$(curl -s \
      -H "Authorization: Bearer $CLOUDFLARE_API_TOKEN" \
      "https://api.cloudflare.com/client/v4/accounts/$CLOUDFLARE_ACCOUNT_ID/pages/projects/jkcoukblog/deployments?per_page=10")
    DEPLOY_STATUS=$(printf '%s' "$DEPLOY_RESP" \
      | jq -r --arg sha "$PUSHED_SHA" \
          '[.result[]? | select(.deployment_trigger.metadata.commit_hash == $sha)] | .[0].latest_stage.status // "pending"' \
      2>/dev/null || echo "pending")
    echo "   Deployment status: $DEPLOY_STATUS (attempt $((ATTEMPT+1))/$MAX_ATTEMPTS)"
    case "$DEPLOY_STATUS" in
      success)
        echo "✅ Deployment complete — waiting 15s for global propagation..."
        sleep 15
        break
        ;;
      failure|canceled)
        echo "❌ Pages deployment $DEPLOY_STATUS — the previous deployment stays live"
        echo "status=$DEPLOY_STATUS" >> "$GITHUB_OUTPUT"
        exit 0
        ;;
    esac
    ATTEMPT=$((ATTEMPT+1))
    sleep 5
  done
  if [ "$DEPLOY_STATUS" != "success" ]; then
    echo "⚠️  Deployment for ${PUSHED_SHA:0:7} did not reach 'success' within timeout"
    echo "   Diagnosing — these are the bits the previous debug block silently swallowed:"
    echo
    echo "   [a] CF API success flag + error array:"
    printf '%s' "$DEPLOY_RESP" \
      | jq '{success, errors, messages, result_count: (.result | length? // 0)}' \
          2>&1 | sed 's/^/       /'
    echo
    echo "   [b] First 3 deployments returned (id / status / commit / created):"
    printf '%s' "$DEPLOY_RESP" \
      | jq -r '
          .result[0:3][]? as $d
          | "       - \($d.id[:8]) / \($d.latest_stage.name // "?"):\($d.latest_stage.status // "?") / \($d.deployment_trigger.metadata.commit_hash[:7] // "?") / \($d.created_on // "?")"
        ' 2>&1
    echo
    echo "   [c] Did *any* returned deployment match $PUSHED_SHA?"
    printf '%s' "$DEPLOY_RESP" \
      | jq -r --arg sha "$PUSHED_SHA" \
          '[.result[]? | select(.deployment_trigger.metadata.commit_hash == $sha)] | "       matches: \(length)"' \
          2>&1
    echo
    echo "   [d] Raw response preview (first 600 chars):"
    printf '%s' "${DEPLOY_RESP:0:600}" | sed 's/^/       /'
    echo
    echo "   Continuing with a 30s safety buffer..."
    sleep 30
    DEPLOY_STATUS="timeout"
  fi
  echo "status=$DEPLOY_STATUS" >> "$GITHUB_OUTPUT"
else
  echo "⚠️  CF API credentials not set — sleeping 30s to allow deployment propagation..."
  sleep 30
  echo "status=unknown" >> "$GITHUB_OUTPUT"
fi
