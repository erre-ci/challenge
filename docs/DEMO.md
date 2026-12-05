# Demo

A guide to test the lab in the eleven demo steps of the challenge, in order.
Run every command from the root of your clone.

## Prerequisites

- An arm64 machine, macOS or Linux, with 4 CPUs, 8 GiB of memory and 31 GiB
  of disk: the NetBox image is published for `linux/arm64` only
- Git and GNU Make (on macOS, the Xcode Command Line Tools)
- [CRC](https://console.redhat.com/openshift/create/local) 2.65.0, and the pull
  secret from the same page: `crc start` asks for it
- [Helm](https://helm.sh/docs/intro/install/) 4.3.2
- [Python](https://www.python.org/downloads/) 3.13
- `oc` in your terminal: run `eval "$(crc oc-env)"` in each new terminal
- [Docker](https://docs.docker.com/get-started/get-docker/) with Buildx, for
  step 2
- A GitHub account, for steps 7 to 9

Argo CD deploys what it reads from a Git repository. Steps 7 to 9 commit
changes, so they need a fork that you can push to. The other steps work on a
clone of this repository.

> [!IMPORTANT]
> If you plan to run steps 7 to 9, do [Use your fork](#use-your-fork) before step 1: Argo CD must read your fork from the installation.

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
`main` through a pull request with green checks. In a fork you can push to
`main` directly, and the steps below do so.

Then skip the clone command of step 1: you already have a clone.

## 1. Clone the repository

```bash
git clone --recurse-submodules https://github.com/erre-ci/challenge.git && cd challenge
```

`--recurse-submodules` also gets the NetBox fork in `netbox/`. Check it:

```bash
git submodule status
```

It worked if the output shows the commit of `netbox/` and the tag
`v4.7.6-lab.1`, like this:

```text
 4e6818903991c216c43aa044490520e819dc04f2 netbox (v4.7.6-lab.1)
```

The main folders are:

- `argocd/`: what Argo CD deploys
- `apps/netbox/`: the NetBox values, shared and per environment
- `charts/`: the Helm charts
- `netbox/`: the NetBox fork, with the Dockerfile

## 2. Build the image

```bash
make image
```

The command builds `netbox:test` from the submodule `netbox/`. Then it runs
Django's `manage.py check` in the image. It worked if the output ends with
`System check identified no issues`. The lab itself pulls the published image.
The pipeline of the NetBox fork builds and checks it in the same way.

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

3. Wait until `oc -n argocd get application argocd` shows the Application. An
    Application is the Argo CD object that deploys one part of the lab; `root`
    creates this one.

4. Sync it by hand, on the first installation only. A sync applies what Git
    says: this one applies the network policy of the `argocd` namespace.
    [Upgrade Argo CD](RUNBOOK.md#upgrade-argo-cd) explains the command.

    ```bash
    oc -n argocd patch application argocd --type merge \
      -p '{"operation":{"initiatedBy":{"username":"engineer"},"sync":{"syncOptions":["ServerSideApply=true"]}}}'
    ```

### Verify

Check that the lab is ready:

```bash
oc -n argocd get applications
make smoke
```

If it is not ready, wait and run the two commands again: the cluster pulls the
images and NetBox migrates the database. On one clean run, the lab was ready
about 9 minutes after `make argocd` started. A working lab prints:

```text
NAME                        SYNC STATUS   HEALTH STATUS
argocd                      Synced        Healthy
netbox-dev                  Synced        Healthy
platform-external-secrets   Synced        Healthy
platform-grafana            Synced        Healthy
platform-prometheus         Synced        Healthy
platform-vault              Synced        Healthy
root                        Synced        Healthy

netbox-dev ok on <commit>
```

If `make smoke` fails, its message names the layer to check first:

| Message | First check |
|---|---|
| `is not Synced and Healthy` | Argo CD: [Troubleshooting](RUNBOOK.md#troubleshooting) |
| `/api/status/ did not answer` | The Route, the token or the database: [NetBox does not answer](RUNBOOK.md#netbox-does-not-answer) |
| `reports no running worker` | The worker starts after the web rollout: wait, then read `oc -n netbox-dev get pods` |

## 4. Check the pods, Services, Route and configuration

Run:

```bash
oc -n netbox-dev get pods,svc,endpointslices,route,configmap,externalsecret
```

It worked if:

- the web, worker, PostgreSQL and Valkey pods are `1/1` and `Running`
- the Route `netbox-dev` has a host, such as
  `netbox-dev-netbox-dev.apps.crc.testing`
- the ConfigMap `netbox-dev` and the ExternalSecret `netbox-dev-vault` are
  listed; the ExternalSecret copies the secrets from Vault

## 5. Call the endpoints

### Usage

`make inventory` records the cluster in NetBox:
[Record the cluster in NetBox](RUNBOOK.md#record-the-cluster-in-netbox)
lists what it writes.

```bash
make inventory
```

In the browser, open the host and log in as `admin`, with the password that
these commands print. NetBox answers on its Route, the OpenShift object that
makes it reachable from outside the cluster.

```bash
oc -n netbox-dev get route netbox-dev -o jsonpath='{.spec.host}{"\n"}'
oc -n netbox-dev get secret netbox-secrets -o jsonpath='{.data.password}' | base64 -d
```

The home page lists every recorded Service with the images of its pods:

![NetBox home page on dev after make inventory: the cluster, the exposed Services, the images of the pods behind each](images/netbox-home.png)

The first command prints the host, such as
`netbox-dev-netbox-dev.apps.crc.testing`.

### The API

Ask NetBox for its status, then read back the Services that `make inventory`
recorded in [Usage](#usage):

```bash
host=$(oc -n netbox-dev get route netbox-dev -o jsonpath='{.spec.host}')
auth=$(oc -n netbox-dev get secret netbox-secrets \
  -o go-template='Authorization: Bearer nbt_{{.data.api_key | base64decode}}.{{.data.api_token | base64decode}}')

curl -sk -H "$auth" "https://$host/api/status/"
curl -sk -H "$auth" "https://$host/api/ipam/services/?q=netbox-dev&brief=1"
```

It worked if:

- the first call returns `"netbox-version":"4.7.6"` and
  `"rq-workers-running":1`
- the second call returns the three Services of NetBox

To see only the Services of `netbox-dev` in the browser, open IPAM, then
Application Services, and search for that name.

![The Services of the netbox-dev namespace in NetBox, with the images of their pods](images/demo-services.png)

## 6. Check health, readiness, logs and metrics

Run:

```bash
oc -n netbox-dev describe deployment netbox-dev | grep -E 'Liveness|Readiness|Startup'
oc -n netbox-dev get pods
oc -n netbox-dev logs deploy/netbox-dev -c netbox --tail=5
oc -n monitoring exec deploy/prometheus-server -c prometheus-server -- promtool query instant http://localhost:9090 \
  'sum by (status) (rate(django_http_responses_total_by_status_total{namespace="netbox-dev"}[5m]))'
oc -n monitoring get route grafana
oc -n monitoring get secret grafana-admin -o jsonpath='{.data.admin-password}' | base64 -d
```

It worked if:

- the first command shows three probes: liveness on the port, readiness and
  startup on `GET /login/`
- the `READY` column of the web pod is `1/1`: the readiness probe passes
- the log lines are JSON objects
- the query returns one request rate per HTTP status
- the last two commands print the host of Grafana and the password of its
  `admin` user; Grafana has the NetBox dashboard

![The NetBox dashboard in Grafana: pods up, request rate, latency](images/demo-grafana.png)

## 7. Roll out an update

In your fork, move `dev` to the next published image. In
`apps/netbox/values.yaml`, change the tag from `v4.7.6-lab.1`:

```yaml
netbox:
  image:
    tag: "v4.7.6-lab.2"
```

Run: move the submodule to the same tag, commit, push, and wait.

```bash
git -C netbox fetch --depth 1 origin tag v4.7.6-lab.2 && git -C netbox checkout v4.7.6-lab.2
git commit -am "NetBox image v4.7.6-lab.2"
git push
oc -n argocd annotate application netbox-dev argocd.argoproj.io/refresh=normal --overwrite
until scripts/netbox-ok.sh dev "$(git rev-parse HEAD)"; do sleep 10; done
```

While the loop runs, `oc -n netbox-dev get pods` shows a new web pod next to the
old one. The new pod replaces the old one when it is ready. The worker is
recreated at once and starts when the web rollout ends.

It worked if the loop ends with `netbox-dev ok on <commit>`.

The new release writes its tag in every access log line. Check the last one:

```bash
oc -n netbox-dev logs deploy/netbox-dev -c netbox --tail=50 | grep granian.access | tail -1
```

It worked if the line ends with `"release": "v4.7.6-lab.2"`. The lines of
`v4.7.6-lab.1` have no `release` field.

Then record the release in NetBox:

```bash
make inventory
```

It worked if the command reports one object updated: the Service of NetBox,
whose pods now run `v4.7.6-lab.2`. In NetBox, open Operations, then Change
Log: the entry for the Service shows the image before and after the release.

![The change NetBox recorded for its own Service: the image from lab.1 to lab.2](images/demo-change.png)

## 8. Break a release

In the same file, set a tag that does not exist:

```yaml
netbox:
  image:
    tag: "v4.7.6-lab.404"
```

Run:

```bash
git commit -am "An image tag that does not exist"
git push
oc -n argocd annotate application netbox-dev argocd.argoproj.io/refresh=normal --overwrite
```

When `oc -n netbox-dev get pods` shows a new web pod, read what happened:

```bash
oc -n netbox-dev get pods
oc -n netbox-dev get events --sort-by=.lastTimestamp | grep -i pull
oc -n netbox-dev rollout status deployment/netbox-dev --timeout=30s
oc -n argocd get application netbox-dev
```

Example output of `oc -n netbox-dev get pods` from one run; names and ages
differ on your cluster:

```text
NAME                                 READY   STATUS             RESTARTS   AGE
netbox-dev-cdcb6d5db-glst7           0/1     ImagePullBackOff   0          23s
netbox-dev-ddd8b8988-gnrtv           1/1     Running            0          94s
netbox-dev-postgresql-0              1/1     Running            0          3h3m
netbox-dev-valkey-primary-0          1/1     Running            0          3h3m
netbox-dev-worker-6484bbf6b6-2tlsg   0/1     Init:0/1           0          18s
```

It worked if:

- the new web pod stays in `ImagePullBackOff`, and the old pod is still
  `1/1` and serves NetBox
- the pull event says `manifest unknown`: the tag is wrong
- the rollout times out, and the Application is `Synced` and `Progressing`
- the worker waits for the web rollout, so `/api/status/` reports
  `"rq-workers-running":0`

[Troubleshooting](RUNBOOK.md#troubleshooting) lists the other causes of a pull error.

## 9. Roll back

Run: revert the last commit, push, and wait.

```bash
git revert --no-edit HEAD
git push
oc -n argocd annotate application netbox-dev argocd.argoproj.io/refresh=normal --overwrite
until scripts/netbox-ok.sh dev "$(git rev-parse HEAD)"; do sleep 10; done
```

It worked if the loop ends with `netbox-dev ok on <commit>`.

The revert restores the previous image tag. It does not restore data: a
release that changes the database schema needs its own recovery plan. See
[Restore the database](RUNBOOK.md#restore-the-database) and [Roll back a release](RUNBOOK.md#roll-back-a-release).

## 10. Krateo evaluation

[Krateo evaluation](KRATEO.md) says if, when and how to adopt Krateo.

## 11. AI example

[One example](AI-USAGE.md#one-example) follows one case of AI use: the input,
the reasoning, the output, the check and the value.

## Remove the lab

`crc stop` stops the cluster and keeps its data; `crc delete` removes it.
