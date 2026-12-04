# Demo

A guide to test the lab: the eleven steps of the challenge, in order. Run
every command from the root of your clone.

## What you need

- An arm64 machine, macOS or Linux, with 4 CPUs, 8 GiB of memory and 31 GiB
  of disk: the NetBox image is published for `linux/arm64` only
- Git and GNU Make (on macOS, the Xcode Command Line Tools)
- [CRC](https://console.redhat.com/openshift/create/local) 2.65.0, and the pull
  secret from the same page: `crc start` asks for it
- [Helm](https://helm.sh/docs/intro/install/) 4.3.2
- [Python](https://www.python.org/downloads/) 3.13
- [Docker](https://docs.docker.com/get-started/get-docker/) with Buildx, for
  step 2
- `oc` in your terminal: run `eval "$(crc oc-env)"` in each new terminal
- A GitHub account, for steps 7 to 9

Argo CD deploys what it reads from a Git repository. Steps 1 to 6 do not
change Git, so they work on a clone of this repository. Steps 7 to 9 commit
changes, so they need a fork you can push to.

> [!IMPORTANT]
> If you plan to run them, do [Use your fork](#use-your-fork) now, before step 1: Argo CD must read your fork from the installation.

## Use your fork

Fork this repository on GitHub, then run the commands below: they point Argo CD
at the fork. Set `me` to your GitHub user.

```bash
me=your-github-user
git clone --recurse-submodules "https://github.com/$me/challenge.git"
cd challenge
grep -rl 'erre-ci/challenge' argocd |
  xargs perl -pi -e "s#erre-ci/challenge#$me/challenge#g"
git commit -am "Point Argo CD at this fork"
git push
```

Eleven files change, all under `argocd/`. In this repository a change reaches
`main` through a pull request with green checks; in a fork you can push to
`main` directly, and the steps below do so.

## 1. Clone the repository

If you cloned your fork, skip this step.

```bash
git clone --recurse-submodules https://github.com/erre-ci/challenge.git
cd challenge
```

The layout is in [Directory structure][directory-structure].

## 2. Build the image

```bash
make image
```

The command builds `netbox:test` from the submodule `netbox/` and runs
Django's `manage.py check` in the image. The check ends with
`System check identified no issues`. The lab itself pulls the published
image, which the pipeline of the NetBox fork builds and checks in the same way.

## 3. Install the lab

1. Start the cluster:

    ```bash
    crc config set preset microshift
    crc config set cpus 4
    crc config set memory 8192
    crc config set disk-size 31
    crc setup && crc start && eval "$(crc oc-env)"
    ```

2. Install Argo CD, which then deploys the lab from Git:

    ```bash
    python3.13 -m venv .venv && source .venv/bin/activate
    make deps argocd
    ```

3. Wait until `oc -n argocd get application argocd` shows the Application,
    the Argo CD object that deploys one part of the lab.

4. Sync it by hand, on the first installation only.
    [Upgrade Argo CD](RUNBOOK.md#upgrade-argo-cd) explains the command.

    ```bash
    oc -n argocd patch application argocd --type merge \
      -p '{"operation":{"initiatedBy":{"username":"engineer"},"sync":{"syncOptions":["ServerSideApply=true"]}}}'
    ```

5. Check the result. The lab is ready when the first command shows every
    Application `Synced` and `Healthy`, and the smoke test, a short check
    that NetBox works, prints `netbox-dev ok on <commit>`. If not, wait and
    run them again.

    ```bash
    oc -n argocd get applications
    make smoke
    ```

## 4. Inspect the pods, Services, Route and configuration

```bash
oc -n netbox-dev get pods,svc,endpointslices,route,configmap,externalsecret
```

The output shows the web and worker pods, PostgreSQL and Valkey. It also shows
the Route, which exposes NetBox outside the cluster, the ConfigMap
`netbox-dev` and the ExternalSecret that copies the secrets from Vault.

## 5. Call the endpoints

Ask NetBox for its status, record the cluster in it, then read the record back
through the API.

```bash
host=$(oc -n netbox-dev get route netbox-dev -o jsonpath='{.spec.host}')
auth=$(oc -n netbox-dev get secret netbox-secrets \
  -o go-template='Authorization: Bearer nbt_{{.data.api_key | base64decode}}.{{.data.api_token | base64decode}}')

curl -sk -H "$auth" "https://$host/api/status/"
make inventory
curl -sk -H "$auth" "https://$host/api/ipam/services/?q=netbox-dev&brief=1"
```

The first call returns the NetBox version and `"rq-workers-running":1`. `make
inventory` records the cluster:
[Record the cluster in NetBox](RUNBOOK.md#record-the-cluster-in-netbox) lists
what it writes. The first run on a new NetBox ends with one line,
`netbox-dev: <n> created, 0 updated, 0 unchanged, 0 deleted`; a later run
prints the same number as unchanged. The last call returns the three Services
of NetBox.

In the browser, open the host and log in as `admin`, with the password that
this command prints:

```bash
oc -n netbox-dev get secret netbox-secrets -o jsonpath='{.data.password}' | base64 -d
```

The home page lists every recorded Service with the images of its pods. To
see only the Services of the `netbox-dev` namespace, as in the screenshot
below, open IPAM, then Application Services, and search for that name.

![The Services of the netbox-dev namespace in NetBox, with the images of their pods](images/demo-services.png)

## 6. Check health, logs and metrics

```bash
oc -n netbox-dev describe deployment netbox-dev | grep -E 'Liveness|Readiness|Startup'
oc -n netbox-dev logs deploy/netbox-dev -c netbox --tail=5
oc -n monitoring exec deploy/prometheus-server -c prometheus-server -- promtool query instant http://localhost:9090 \
  'sum by (status) (rate(django_http_responses_total_by_status_total{namespace="netbox-dev"}[5m]))'
oc -n monitoring get route grafana
oc -n monitoring get secret grafana-admin -o jsonpath='{.data.admin-password}' | base64 -d
```

The output shows the three probes, log lines in JSON and one request rate per
HTTP status. The last two commands print the host of Grafana and the password
of its `admin` user: Grafana has the NetBox dashboard.

![The NetBox dashboard in Grafana: pods up, request rate, latency](images/demo-grafana.png)

## 7. Update the image

In your fork, update `dev` to the next published image. In
`apps/netbox/values.yaml` change the tag from `v4.7.6-lab.1`:

```yaml
netbox:
  image:
    tag: "v4.7.6-lab.2"
```

Move the submodule to the same tag, commit and push:

```bash
git -C netbox fetch --depth 1 origin tag v4.7.6-lab.2 && git -C netbox checkout v4.7.6-lab.2
git commit -am "NetBox image v4.7.6-lab.2"
git push
oc -n argocd annotate application netbox-dev argocd.argoproj.io/refresh=normal --overwrite
until scripts/netbox-ok.sh dev "$(git rev-parse HEAD)"; do sleep 10; done
```

The loop repeats the smoke test until `dev` runs the new commit. Meanwhile
`oc -n netbox-dev get pods` shows that a new web pod starts next to the old one
and replaces it when ready. The worker is recreated at once and starts when
the web rollout ends.

Next, record the release in NetBox:

```bash
make inventory
```

The command prints one object updated, the Service of NetBox: its pods now
run `v4.7.6-lab.2`.

NetBox keeps a change log of every object. In the web interface, open
Operations, then Change Log: the entry for the Service shows the image before
and after the release. NetBox now holds a record of the release that does not
depend on Git.

![The change NetBox recorded for its own Service: the image from lab.1 to lab.2](images/demo-change.png)

## 8. Break a release and troubleshoot

In the same file, set a tag that does not exist:

```yaml
netbox:
  image:
    tag: "v4.7.6-lab.404"
```

Commit and push:

```bash
git commit -am "An image tag that does not exist"
git push
oc -n argocd annotate application netbox-dev argocd.argoproj.io/refresh=normal --overwrite
```

Once `oc -n netbox-dev get pods` shows a new web pod, read what happened:

```bash
oc -n netbox-dev get pods
oc -n netbox-dev get events --sort-by=.lastTimestamp | grep -i pull
oc -n netbox-dev rollout status deployment/netbox-dev --timeout=30s
oc -n argocd get application netbox-dev
```

```text
NAME                                 READY   STATUS             RESTARTS   AGE
netbox-dev-cdcb6d5db-glst7           0/1     ImagePullBackOff   0          23s
netbox-dev-ddd8b8988-gnrtv           1/1     Running            0          94s
netbox-dev-postgresql-0              1/1     Running            0          3h3m
netbox-dev-valkey-primary-0          1/1     Running            0          3h3m
netbox-dev-worker-6484bbf6b6-2tlsg   0/1     Init:0/1           0          18s
```

The new web pod stays in `ImagePullBackOff` while the old pod keeps serving,
the rollout times out and the Application is `Synced` and `Progressing`. The
worker stops: it is recreated and waits for the web rollout, so `/api/status/`
reports `"rq-workers-running":0`.

The pull event says why: here `manifest unknown`, so the tag is wrong.
[Troubleshooting](RUNBOOK.md#troubleshooting) lists the other causes.

## 9. Roll back

Revert the last commit and push:

```bash
git revert --no-edit HEAD
git push
oc -n argocd annotate application netbox-dev argocd.argoproj.io/refresh=normal --overwrite
until scripts/netbox-ok.sh dev "$(git rev-parse HEAD)"; do sleep 10; done
```

Argo CD restores the previous tag and the loop ends when the smoke test passes
again. The runbook has the general procedure in
[Roll back a release](RUNBOOK.md#roll-back-a-release).

## 10. Read the Krateo evaluation

The [Krateo evaluation](KRATEO.md) says what Krateo would add and why the
decision is to adopt it later.

## 11. Read the AI usage page

The [AI usage](AI-USAGE.md) page says which models were used, and for what.
[One example](AI-USAGE.md#one-example) follows one case from the question to
the check.

[directory-structure]: https://github.com/erre-ci/challenge/blob/main/README.md#directory-structure
