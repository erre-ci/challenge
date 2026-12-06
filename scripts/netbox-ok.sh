#!/usr/bin/env bash
# netbox-ok.sh <env> [commit]: netbox-<env> is Synced and Healthy on <commit>
# (default: the revision Argo CD reports) and its API reports a running worker.
set -euo pipefail

app="netbox-${1:?usage: netbox-ok.sh <env> [commit]}"
oc() { command oc --request-timeout=10s "$@"; }

state=$(oc -n argocd get application "$app" \
  -o jsonpath='{.status.sync.revision} {.status.sync.status} {.status.health.status}')
commit=${2:-${state%% *}}
[ "$state" = "$commit Synced Healthy" ] || { echo "$app is not Synced and Healthy on $commit: $state" >&2; exit 1; }

host=$(oc -n "$app" get route "$app" -o jsonpath='{.spec.host}')
# curl reads the header from stdin (--header @-), so the token does not appear in the process list.
api_status=$(oc -n "$app" get secret netbox-secrets -o go-template='Authorization: Bearer nbt_{{.data.api_key | base64decode}}.{{.data.api_token | base64decode}}{{"\n"}}' |
  curl -sfk --max-time 10 --header @- "https://$host/api/status/") ||
  { echo "$app: /api/status/ did not answer" >&2; exit 1; }
grep -Eq '"rq-workers-running": ?[1-9]' <<<"$api_status" ||
  { echo "$app: /api/status/ reports no running worker" >&2; exit 1; }
echo "$app ok on $commit"
