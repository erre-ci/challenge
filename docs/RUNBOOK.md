# Runbook

Procedures to check, repair and change the lab.

Before you start:

- You need the lab installed and a clone of this repository. The procedures
  that change Git also need the right to merge pull requests.
- Run the commands from the repository root, in Bash or Zsh.
- Put `oc` on the `PATH` with `eval "$(crc oc-env)"`, then select the cluster
  with `oc config use-context microshift`.
- Choose the environment once in the terminal, `dev` or `prod`, with the two
  lines below. The commands use these two variables, and most fail without
  them. Set them again in a new terminal.

```bash
env=dev
NS=netbox-$env
```

`prod` is off by design: before you run a procedure on it, follow
[Switch the environment](#switch-the-environment).
[Environments](ARCHITECTURE.md#environments) lists how the two differ.

- [Incident response](#incident-response): something is broken
- [Troubleshooting](#troubleshooting): the method and the known symptoms
- [Routine maintenance](#routine-maintenance): checks, backups, upgrades
- [Tasks](#tasks): releases, promotion, alerting

## Incident response

### NetBox does not answer

Find out whether the Route, the readiness, the token or the database is the
cause, before changing anything.

1. Read the signals. The router answers `503` both for a Route it does not
    know and for a Service with no ready pod. The `READY` column of the web pod
    shows which one it is. The `ENDPOINTS` column of the slice `netbox-<env>-…`
    lists the address of the pod even when the pod is not ready. The last call
    sends the API token.

    ```bash
    host=$(oc -n $NS get route $NS -o jsonpath='{.spec.host}')
    curl -sk -o /dev/null -w '%{http_code}\n' --max-time 10 "https://$host/login/"
    oc -n $NS get pods,endpointslices
    auth=$(oc -n $NS get secret netbox-secrets \
      -o go-template='Authorization: Bearer nbt_{{.data.api_key | base64decode}}.{{.data.api_token | base64decode}}')
    curl -sk -o /dev/null -w '%{http_code}\n' --max-time 10 -H "$auth" "https://$host/api/status/"
    ```

2. **Route:** `/login/` fails while the web pod is `1/1` and its address is in
    `ENDPOINTS`. A `400` means the host is missing from `allowedHosts`. If the
    request times out, inspect the network policy of the namespace:
    `oc -n $NS get networkpolicy`.

    ```bash
    oc -n $NS get route $NS
    ```

3. **Readiness:** `/login/` fails while the web pod is `0/1` with no new
    restart. The pod runs, but `/login/` fails or takes more than 1 s.

    ```bash
    oc -n $NS describe pod -l app.kubernetes.io/component=netbox
    oc -n $NS logs deploy/$NS -c netbox --tail=200 | grep -Fv granian.access
    ```

4. **Token:** `/login/` answers `200` and the API answers `403`: NetBox
    refuses the token in `netbox-secrets`. Check that External Secrets copied
    it from Vault:

    ```bash
    oc -n $NS get externalsecret
    ```

5. **Database:** `/login/` answers `200` and the API answers `500`. The
    readiness probe does not see the database: with PostgreSQL stopped on
    `dev`, the pod stayed `1/1`.

    ```bash
    oc -n $NS get pods,pvc
    oc -n $NS logs $NS-postgresql-0 --tail=50
    oc -n $NS logs deploy/$NS -c netbox --tail=200 | grep django.request
    ```

    When PostgreSQL is back, log in to NetBox as `admin` and open Background
    Tasks in the Admin menu. Requeue each task that the queue `default` lists
    as Failed. A periodic job that failed on the database is not scheduled
    again, and the smoke test does not see it.

**Expected result:** you can name one cause, with the observation that shows it.
The fix is a pull request or, when a release caused it,
[Roll back a release](#roll-back-a-release).

### Roll back a release

1. Confirm that the release is the cause: a new pod that does not become
    ready, next to an old pod that still serves.

    ```bash
    oc -n argocd get application $NS
    oc -n $NS get pods
    oc -n $NS get events --sort-by=.lastTimestamp | tail -20
    ```

2. Revert the pull request that brought the change, and merge. For `prod`, the
    one to revert is the promotion; then sync as in [Switch the
    environment](#switch-the-environment). A revert does not undo a database
    migration. To go back to the old data, follow [Restore the
    database](#restore-the-database) with a dump taken before the release.

3. Follow the rollout as in step 3 of [Release](#release): on `dev` the loop
    ends when the smoke test passes on the revert commit. On `prod`,
    `scripts/sync-prod.sh` waits by itself.

**Expected result:** the Application is `Synced` and `Healthy` on the revert
commit, or for `prod` on the commit of the earlier tag, and the smoke test
passes.

### Recover Argo CD

Use this procedure when Argo CD cannot sync its own fix.

1. Reinstall from a clean checkout of `origin/main`, with the virtual
    environment of the installation active:

    ```bash
    make argocd
    ```

2. If the network policy of the `argocd` namespace blocks the controller,
    merge the fix and sync as in [Upgrade Argo CD](#upgrade-argo-cd). If that
    is blocked too, delete the policy and sync again: the fixed one comes back.
    Until then, the namespace has no network policy.

    ```bash
    oc -n argocd delete networkpolicy default-deny-except-listed
    ```

**Expected result:** `oc -n argocd get applications` shows every Application
`Synced` and `Healthy`.

### Vault stays sealed

After a restart the `bank-vaults` sidecar unseals Vault with the key in the
Secret `vault-unseal-keys`. Use these commands to find why it did not.

```bash
oc -n vault exec vault-0 -c vault -- vault status
oc -n vault get secret vault-unseal-keys
oc -n vault logs vault-0 -c bank-vaults --tail=50
oc -n vault logs deploy/vault-configurer --tail=50
oc get secretstore -A
```

**Expected result:** `vault status` shows `Sealed false` and the SecretStores
are `Valid`. Without the Secret `vault-unseal-keys`, the data of Vault is lost:
the lab keeps the key only there.

### Restore the database

Replace the database of an environment with a dump taken by
[Back up the database](#back-up-the-database).

1. Pause the automated sync of the `root` Application and of the NetBox one:
    otherwise Argo CD starts NetBox again.

    ```bash
    for app in root ${NS:?}; do
      oc -n argocd patch application $app --type merge -p '{"spec":{"syncPolicy":{"automated":null}}}'
    done
    ```

2. Stop NetBox:

    ```bash
    oc -n $NS scale deployment $NS $NS-worker --replicas=0
    oc -n $NS wait --for=delete pod -l 'app.kubernetes.io/component in (netbox,worker)' --timeout=300s
    ```

3. Empty the database, then restore the dump. Without the first command, a
    table that a later release added stays, or stops the restore.

    ```bash
    oc -n $NS exec $NS-postgresql-0 -- sh -c \
      'PGPASSWORD=$(cat "$POSTGRES_PASSWORD_FILE") psql -q -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$POSTGRES_DATABASE" \
         -c "SET client_min_messages = warning" -c "DROP SCHEMA public CASCADE" -c "CREATE SCHEMA public"'
    oc -n $NS exec -i $NS-postgresql-0 -- sh -c \
      'PGPASSWORD=$(cat "$POSTGRES_PASSWORD_FILE") pg_restore --clean --if-exists --exit-on-error -U "$POSTGRES_USER" -d "$POSTGRES_DATABASE"' < $NS.dump
    ```

4. Resume the `root` Application. `dev` then syncs by itself.

    ```bash
    oc -n argocd patch application root --type merge \
      -p '{"spec":{"syncPolicy":{"automated":{"prune":true,"selfHeal":true}}}}'
    ```

5. On `prod` only: with a promotion pull request, point it at the release tag
    that matches the dump. Then sync it:

    ```bash
    scripts/sync-prod.sh
    ```

**Expected result:** NetBox runs on the restored data and the smoke test
passes. In the test on `dev`, a site created after the dump was no longer there
after the restore. The command that empties the database came later and was
tested on a copy: a table added after the dump was gone too.

### Escalate

Escalate, that is ask for help outside the team, when the cause is a defect in
NetBox itself, not in this repository.
Ask in the `#netbox` channel of the NetDev Community Slack, at
[netdev.chat](https://netdev.chat/). Bring the image tag, the command, its
output and the log lines.

## Troubleshooting

Start from the symptom and work from the outside in. Each step either
explains the symptom or excludes a layer:

1. **Argo CD:** `oc -n argocd get applications`. An Application that is not
    `Synced` and `Healthy` means that the cluster differs from Git. The message
    of the Application says where.
2. **Events:** in the namespace, image pulls, probes, scheduling, quota.
3. **Pods and logs:** which container is not ready and what it logged last.
4. **Dependencies:** the ExternalSecret and Vault for a missing Secret,
    PostgreSQL for API errors.

> [!IMPORTANT]
> Do not fix anything by hand on the cluster. Argo CD restores `dev` from Git, so a fix is a pull request and a rollback is a revert.

| Symptom | Cause and fix |
|---|---|
| NetBox does not answer | [NetBox does not answer](#netbox-does-not-answer) |
| Pod `ImagePullBackOff` | Read the pull event: `manifest unknown` or `not found` means the tag is missing from the registry, so fix the tag in `apps/netbox/values.yaml` or follow [Roll back a release](#roll-back-a-release); `unauthorized` or a timeout points to the registry. Until the web rollout ends no worker runs |
| `vault-0` not `Ready`, SecretStore not `Valid` | [Vault stays sealed](#vault-stays-sealed) |
| NetBox answers `400 Bad Request` | The host is not in `allowedHosts` of `apps/netbox/values-<env>.yaml` |
| `exceeded quota` in the events, a Deployment with fewer pods than replicas | Raise `resourceQuota.hard` in `apps/netbox/values-<env>.yaml` |
| Application `not permitted in project` | Add what the message names (the repository, the namespace or the kind) to `argocd/projects/<project>.yaml` |
| Argo CD cannot sync its own fix | [Recover Argo CD](#recover-argo-cd) |
| `make argocd` stops: `Use a clean checkout of origin/main` | Merge the change first, then `git switch main && git pull`; to test a branch on purpose, `REQUIRE_MAIN=no` |
| `make argocd` installs on another cluster than the current one | It always uses the context in `kube_context` of `bootstrap/group_vars/all.yml`: `microshift`, the context that CRC creates |

## Routine maintenance

### Check the status

The smoke test checks that the Application is `Synced` and `Healthy` and that
the API reports a running worker. The last two commands check the paths that
cross namespaces: External Secrets to Vault, and Prometheus to its targets.

```bash
oc -n argocd get applications
make smoke ENV=$env
oc -n vault exec vault-0 -c vault -- vault status
oc -n $NS get pods,svc,endpointslices,route
oc -n $NS describe deployment $NS | grep -E 'Liveness|Readiness|Startup'
oc -n $NS get events --sort-by=.lastTimestamp | tail -20
oc get externalsecret -A
oc -n monitoring exec deploy/prometheus-server -c prometheus-server -- \
  promtool query instant http://localhost:9090 'up == 0'
```

**Expected result:** every Application is `Synced` and `Healthy` and the smoke
test prints `netbox-<env> ok on <commit>`. Vault shows `Sealed false`, every
pod is ready and every ExternalSecret is `SecretSynced`. The last query prints
nothing: every target is up.

### Read logs and metrics

NetBox writes its logs in JSON, at level `INFO` in `prod` and `DEBUG` in `dev`.
The lines of its start, such as the migrations, are plain text. Grafana is at
the host of `oc -n monitoring get route grafana`; the password of its `admin`
user is in the Secret `grafana-admin`, under the key `admin-password`.

Alerting is off: see [Turn alerting on or off](#turn-alerting-on-or-off).

The third command works only after a restart of the container: it prints the
log of the container that ran before.

```bash
oc -n $NS logs deploy/$NS -c netbox --tail=200 | grep -Fv granian.access
oc -n $NS logs deploy/$NS-worker --tail=50
oc -n $NS logs deploy/$NS -c netbox --previous
oc -n monitoring exec deploy/prometheus-server -c prometheus-server -- promtool query instant http://localhost:9090 \
  "sum by (status) (rate(django_http_responses_total_by_status_total{namespace=\"$NS\"}[5m]))"
```

**Expected result:** the log lines are JSON objects and the query returns one
rate per HTTP status. A rate of `500` above zero points to the database: see
[NetBox does not answer](#netbox-does-not-answer).

### Record the cluster in NetBox

`make inventory` runs `scripts/netbox-inventory.py`. The script reads the
cluster of the current `oc` context, in every namespace, and writes to the
NetBox of `netbox-<env>` through its API. It records what does not change
often:

- the cluster and its node
- the pod and Service networks
- one tenant per namespace that has a Service
- every Service that has a ClusterIP, with its ports and its Route
- for each Service, the container images of the pods behind it: the pods of
  its namespace that carry every label of its selector

The script does not record pods: their addresses change at every rollout. A
Service with no pod behind it, for example with zero replicas or without a
selector, is recorded with no image: NetBox shows a dash.

The script marks its objects with the tag `microshift-sync`. A run updates them.
It also deletes the Services, addresses, networks and tenants that are gone from
the cluster, so do not add the tag to your own objects. The script also replaces
the home dashboard of the `admin` user. It needs `oc` and the Python of the
installation; run only one at a time.

```bash
make inventory ENV=$env
```

**Expected result:** the script ends with one line, for example
`netbox-dev: 0 created, 1 updated, 73 unchanged, 0 deleted`, and opens no page.
Log in to NetBox as `admin`: the home page lists the Services and the images
of their pods. After a release, only the Services whose image changed are
updated, and the change log of NetBox shows it before and after.

### Back up the database

Take a backup before a sync that brings database migrations.

```bash
oc -n $NS exec $NS-postgresql-0 -- sh -c \
  'PGPASSWORD=$(cat "$POSTGRES_PASSWORD_FILE") pg_dump -Fc -U "$POSTGRES_USER" "$POSTGRES_DATABASE"' > $NS.dump
```

**Expected result:** `netbox-<env>.dump` is a PostgreSQL custom-format dump,
that [Restore the database](#restore-the-database) uses.

### Upgrade Argo CD

Argo CD does not sync itself. Change the chart version in the `argocd`
Application ([manifest][argocd-application]) through a pull request. Then run
the command below: it starts the sync by hand, with the options of the
manifest. Run it also after a change to the network policy of the `argocd`
namespace.

> [!CAUTION]
> Never run `helm uninstall` on Argo CD.

```bash
oc -n argocd patch application argocd --type merge \
  -p '{"operation":{"initiatedBy":{"username":"engineer"},"retry":{"limit":10,"backoff":{"duration":"30s","factor":2,"maxDuration":"5m"}},"sync":{"syncOptions":["ServerSideApply=true"]}}}'
oc -n argocd get application argocd -w
```

**Expected result:** the `argocd` Application is `Synced` and `Healthy` and its
pods run the new version.

### Rotate a secret

Change a secret in Vault, never in the Kubernetes Secret. For the database
password, change PostgreSQL first, then Vault. Use letters and digits only.
The block stops before any change when the value is empty.

```bash
(
  printf 'New db_password: ' && read -rs value && echo
  [ -n "$value" ] || exit 1
  printf "ALTER USER netbox PASSWORD '%s';\n" "$value" | oc -n $NS exec -i $NS-postgresql-0 -- sh -c \
    'PGPASSWORD=$(cat "$POSTGRES_PASSWORD_FILE") psql -q -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$POSTGRES_DATABASE"' || exit 1
  printf '%s' "$value" | oc -n vault exec -i vault-0 -c vault -- sh -c '
    VAULT_TOKEN=$(vault write -field=token auth/kubernetes/login role=platform-admin \
       jwt=@/var/run/secrets/kubernetes.io/serviceaccount/token) || exit 1
    export VAULT_TOKEN; exec vault kv patch -mount=secret "$1" db_password=-' sh "netbox/$env" || exit 1
  oc -n $NS annotate externalsecret $NS-vault force-sync="$(date +%s)" --overwrite
  oc -n $NS rollout restart deployment/$NS deployment/$NS-worker
  oc -n $NS rollout status deployment/$NS --timeout=15m
  until scripts/netbox-ok.sh $env; do sleep 10; done
)
```

For `redis_password`, run the same Vault, sync and restart steps: Valkey
restarts by itself when its liveness probe fails with the new password.

**Expected result:** the Secret holds the new value after the forced sync, the
web and worker pods restart, and the smoke test passes. Tested on `dev` for
`db_password` and `redis_password`.

## Tasks

### Release

1. Open a pull request with the change. For a new NetBox image, set
    `netbox.image.tag` in `apps/netbox/values.yaml`. Move the submodule to the
    same tag of the fork: CI checks that the two match.

    ```bash
    tag=v4.7.6-lab.2
    git -C netbox fetch --depth 1 origin tag "$tag" && git -C netbox checkout "$tag" && git add netbox
    ```

2. Merge the pull request. CI must be green: `main` accepts nothing else. Argo
    CD deploys `dev` the next time it polls Git.

3. Follow the rollout. The refresh command avoids the wait for the poll; the
    loop repeats the smoke test until `dev` runs the merged commit.

    ```bash
    git fetch origin main
    oc -n argocd annotate application netbox-dev argocd.argoproj.io/refresh=normal --overwrite
    until scripts/netbox-ok.sh dev "$(git rev-parse FETCH_HEAD)"; do sleep 10; done
    ```

**Expected result:** the web pod is replaced with no downtime, the worker is
recreated and the smoke test passes on the merged commit. If the smoke test
fails, follow [Roll back a release](#roll-back-a-release).

### Promote

`prod` runs a release tag, `netbox-vX.Y.Z`: the `targetRevision` of the
`netbox-prod` Application, in `argocd/disabled/netbox-prod.yaml` while the
environment is off. A published tag never moves: a ruleset refuses to update
or delete `netbox-v*`, and CI rejects any other `targetRevision`.

1. Tag the commit verified in `dev`. From a clean checkout, choose a version
    that is not used yet:

    ```bash
    git ls-remote --tags origin 'refs/tags/netbox-v*'
    tag=netbox-v1.1.0
    git fetch origin main &&
    main=$(git rev-parse FETCH_HEAD) &&
    scripts/netbox-ok.sh dev "$main" &&
    git tag "$tag" "$main" &&
    git push origin "refs/tags/$tag"
    ```

2. On a new branch, set `targetRevision` of the Application to
    `refs/tags/$tag`:

    ```bash
    git switch -c "promote-$tag" "$main"
    ```

3. Open a pull request. Check the rendered diff before you merge.

**Expected result:** the tag is on the remote, at the commit `dev` runs, and the
Application points to it. Nothing changes on the cluster until the sync.

### Switch the environment

Replace `dev` with `prod`, and go back.

1. [Promote](#promote) while `dev` still runs, so that the new tag has the
    current chart.

2. Swap the two Applications with a pull request. Wait for the `root`
    Application to remove `netbox-dev` and create `netbox-prod`.

    ```bash
    git mv argocd/applications/netbox/netbox-dev.yaml argocd/disabled/
    git mv argocd/disabled/netbox-prod.yaml argocd/applications/netbox/
    ```

3. Delete the namespace of `dev`, whose data can be rebuilt:

    ```bash
    oc delete namespace netbox-dev
    ```

4. If the release brings migrations, follow
    [Back up the database](#back-up-the-database) before the sync.

5. Sync `prod` with the script. `prod` has no automated sync, so run the
    script the first time and after each promotion. It waits until the `root`
    Application has applied the last commit. Then it syncs the merged tag and
    removes the objects that the release no longer has.

    ```bash
    scripts/sync-prod.sh
    ```

6. To go back, swap the two files again with a pull request. Delete the other
    namespace when its data is no longer needed:

    ```bash
    oc delete namespace netbox-prod
    ```

**Expected result:** `scripts/sync-prod.sh` ends without an error: the
Application is `Synced` and `Healthy` on the commit of its tag and its smoke
test passes. A first start is slower: the migrations run on an empty database.
After the return, `dev` is rebuilt and its smoke test passes.

### Turn alerting on or off

Alerting is off. It is ready in one file,
`platform/prometheus/values-alerting.yaml`: two rules, `NetBoxDown` and
`NetBoxApiErrors`, and Alertmanager with a Slack destination.

1. Check that the user ID in the file is in the range of the `monitoring`
    namespace. OpenShift refuses a pod with a user ID outside the range.

    ```bash
    oc get namespace monitoring -o jsonpath='{.metadata.annotations.openshift\.io/sa\.scc\.uid-range}{"\n"}'
    ```

2. Create the Secret `alertmanager-slack` in `monitoring`, with the Slack
    webhook URL under the key `url`.

3. Open one pull request with three changes. Add the file to `valueFiles` in
    `argocd/applications/platform/platform-prometheus.yaml`. Allow the kind
    StatefulSet in `argocd/projects/platform.yaml`. In
    `platform/monitoring/network-policies.yaml`, let the `monitoring`
    namespace reach Slack on port 443.

4. To turn alerting off, use two pull requests. The first takes the file out of
    `valueFiles`. The second removes the kind StatefulSet, after Alertmanager is
    gone. In one pull request, the two changes leave the StatefulSet running
    while Argo CD shows `Synced`.

**Expected result:** the pod `alertmanager-0` is ready. In the test on `dev`,
with PostgreSQL stopped, `NetBoxApiErrors` fired and reached Alertmanager; the
delivery to Slack was not tested.

[argocd-application]: https://github.com/erre-ci/challenge/blob/main/argocd/applications/argocd.yaml
