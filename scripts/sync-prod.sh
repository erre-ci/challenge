#!/usr/bin/env bash
# sync-prod.sh: syncs netbox-prod at the commit its release tag points to, then waits for
# the smoke test, scripts/netbox-ok.sh, to pass on it.
# Run it from a clone whose origin is the repository that Argo CD reads.
set -euo pipefail
cd "$(dirname "$0")/.."

oc() { command oc --request-timeout=10s -n argocd "$@"; }

# The root Application copies the release tag from Git into the Application netbox-prod: wait until root has synced the last commit of its branch.
branch=$(oc get application root -o jsonpath='{.spec.source.targetRevision}')
git fetch --quiet origin "$branch"
head=$(git rev-parse 'FETCH_HEAD^{commit}')
oc annotate application root argocd.argoproj.io/refresh=normal --overwrite >/dev/null
for _ in $(seq 60); do
  root=$(oc get application root -o jsonpath='{.status.sync.revision} {.status.sync.status}')
  [ "$root" != "$head Synced" ] || break
  sleep 5
done
[ "$root" = "$head Synced" ] || { echo "root is not Synced on $head: $root" >&2; exit 1; }

tag=$(oc get application netbox-prod -o jsonpath='{.spec.source.targetRevision}')
# A sync started by hand takes neither the sync options nor the retry of the Application unless it repeats them.
sync_options=$(oc get application netbox-prod -o jsonpath='{.spec.syncPolicy.syncOptions}')
retry=$(oc get application netbox-prod -o jsonpath='{.spec.syncPolicy.retry}')
# The commit, not the tag: the smoke test must not pass on the release prod ran before.
git fetch --quiet origin "$tag"
commit=$(git rev-parse 'FETCH_HEAD^{commit}')

# With prune: an object that the release removed would leave prod OutOfSync.
oc patch application netbox-prod --type merge \
  -p '{"operation":{"initiatedBy":{"username":"engineer"},"retry":'"$retry"',"sync":{"revision":"'"$commit"'","prune":true,"syncOptions":'"$sync_options"'}}}'
# Ten minutes: a first start migrates an empty database.
for _ in $(seq 120); do
  if result=$(scripts/netbox-ok.sh prod "$commit" 2>&1); then
    echo "$result"
    exit 0
  fi
  sleep 5
done
echo "netbox-prod did not become ready on $commit: $result" >&2
exit 1
