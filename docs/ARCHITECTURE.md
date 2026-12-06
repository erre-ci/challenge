# Architecture

How the lab is built, in sections taken from arc42, a template for
architecture documents.

![The lab: delivery from Git, the platform services and NetBox on MicroShift](images/how-it-works.svg)

## Goals and constraints

The challenge asks for an open-source application on Kubernetes or OpenShift,
in two logical environments. GitOps must deploy it, and it must be observable,
configurable and easy to update. The lab adds three goals of its own:

- everything on the cluster comes from Git, Argo CD included
- no secret value is ever in Git
- the runbook alone is enough to diagnose a failure and roll back a release

Three constraints:

- **4 CPUs and 8 GiB:** the size of the CRC virtual machine. With one NetBox
  environment the lab uses about 5 GiB, so `prod` stays off to leave some
  memory free, and the monitoring stack is small.
- **A local arm64 cluster:** GitHub cannot reach it, so Argo CD pulls from Git;
  the NetBox image is built for arm64.
- **No cloud service:** the database, the cache and Vault run in the cluster.

## Context

| Outside the cluster | What it does with the lab |
|---|---|
| Client, a browser or an API consumer | Reaches NetBox over HTTPS through its Route |
| Engineer | Installs Argo CD with `make`, opens pull requests, syncs `prod` and Argo CD by hand |
| This repository on GitHub | Source of every manifest; its CI validates each pull request and each push to `main` |
| The fork on GitHub | Builds, scans, signs and publishes the NetBox image |
| Registries and Helm repositories | Serve the images and the charts the cluster pulls |

## Components

| Component | Namespace | Role |
|---|---|---|
| Ansible (`bootstrap/`) | Engineer's machine | `argocd.yml` installs Argo CD with Helm and creates the `root` Application |
| Argo CD | `argocd` | Syncs every Application from Git, itself included: one `root` Application creates the others (app of apps). Its server is off: no web interface, only `oc` |
| Vault | `vault` | Holds every secret; the Bank-Vaults operator initialises Vault, unseals it (opens it after each restart) and configures it from the Vault resource in Git |
| External Secrets | `external-secrets` | Generates the missing secrets in Vault once (PushSecret), copies them into `netbox-secrets` and `grafana-admin` |
| NetBox web, worker, PostgreSQL, Valkey | `netbox-<env>` | The workload, deployed by `charts/netbox` around the official chart; see [Parts used][parts-used] |
| Prometheus, Grafana | `monitoring` | NetBox metrics and dashboard |
| Logs | Every namespace | JSON on stdout for NetBox, read with `oc logs`; no central store |

## NetBox: flows, storage and configuration

| From | To | Protocol | What |
|---|---|---|---|
| Client (browser or API consumer) | Route `netbox-<env>` | HTTPS (edge TLS; HTTP redirects) | UI and REST or GraphQL API |
| Route | web pod, through the Service (80) | HTTP 8080 | Granian serves Django |
| Web | PostgreSQL | TCP 5432 | Data; migrations when the web pod starts |
| Web, worker | Valkey | TCP 6379 | Cache; the worker takes jobs from the queue |
| Worker | PostgreSQL | TCP 5432 | Background jobs read and write data |
| Prometheus | Web | HTTP 8080, `/metrics` | NetBox metrics; one Granian process per pod, so every scrape reads the same counters |
| kubelet | Web | HTTP 8080 | Readiness and startup `GET /login/`; liveness on the port |
| External Secrets | Vault | HTTPS 8200 | Reads and writes the secrets |
| Engineer, with `make inventory` | Route `netbox-<env>` | HTTPS, REST API | Records the cluster in NetBox |

The worker starts after the web rollout.

- **Storage:** three volumes of 1 GiB each per environment: media, PostgreSQL
  and Valkey. Argo CD keeps the media volume when it prunes (removes what is no
  longer in Git) or deletes the Application. Vault has one more.
- **Configuration:** the ConfigMap `netbox-<env>` (NetBox settings from
  `apps/netbox/values*.yaml`) and the Secret `netbox-secrets` (from Vault),
  which web, worker, PostgreSQL and Valkey read.
- **Extension points:** plugins, custom scripts, event rules with webhooks,
  custom fields, and the REST and GraphQL API.

## How a change reaches the cluster

1. A pull request to `main` runs the checks listed in [Tests][tests]: the branch
    accepts only pull requests with green CI.
2. The `root` Application syncs `argocd/` from that branch: the AppProjects
    first, then the Applications.
3. `dev` and the shared services follow it with automated sync, which also
    undoes manual changes on the cluster. Argo CD itself is the exception: an
    engineer syncs its Application by hand.
4. `prod` follows a release tag (`netbox-vX.Y.Z`) and has no automated sync. A
    promotion tags a commit that `dev` runs, and a pull request moves the
    environment to that tag. Then an engineer syncs it, as in [Switch the
    environment](RUNBOOK.md#switch-the-environment).
5. Vault follows Git too: its operator applies the Vault resource (policies,
    roles).

## Environments

`dev` and `prod` are two namespaces from the same chart, with these differences:

| | `dev` | `prod` |
|---|---|---|
| State | On | Off by design; see [Switch the environment](RUNBOOK.md#switch-the-environment) |
| Git revision | `main` | A release tag, `netbox-vX.Y.Z` |
| Sync | Automated | By hand, with `scripts/sync-prod.sh` |
| Log level | `DEBUG` | `INFO` |
| Web requests | 250m CPU, 512Mi | 500m CPU, 768Mi |
| Web limits | 1 CPU, 1024Mi | 1 CPU, 1536Mi |
| Worker memory limit | 512Mi | 768Mi |
| Quota on requests | 1500m CPU, 3Gi | 2 CPU, 4Gi |

The shared services (Argo CD, Vault, External Secrets, Prometheus, Grafana) are
one set for both environments and follow `main`.

## Security model

- **What may be deployed:** AppProjects limit the sources, namespaces and kinds
  of each Application; `default` allows nothing. Kyverno checks every rendered
  manifest in CI. It asks for explicit image tags (a digest when a tag moves)
  and for CPU and memory requests and limits. It refuses a pod that asks for
  root or for access to the node. It also refuses a Secret that does not come
  from Vault, and an allow-all network rule.
- **Secrets:** One Vault role per consumer, bound to its service account, that
  reads and creates only its own path.
- **Workload identity:** Web and worker share one service account; PostgreSQL
  and Valkey have their own. Only the worker mounts its service account
  token, because its init container waits for the web rollout. Its Role can
  only read Deployments, StatefulSets and ReplicaSets in its namespace.
  NetBox containers run non-root with a read-only root filesystem and no
  capabilities.
- **Network:** One policy per namespace denies everything except its own pods,
  DNS and port 6443, where the API server answers, plus:

| Namespace | Also allowed | What it stops |
|---|---|---|
| `netbox-<env>` | in: the router and Prometheus, port 8080 | NetBox, exposed and able to call webhooks, reaching Vault, other namespaces or the internet |
| `vault` | in: the External Secrets controller, port 8200 | Any other pod reaching Vault, even with a stolen token |
| `external-secrets` | out: Vault, port 8200 | The component that holds every secret sending it out |
| `monitoring` | in: the router to Grafana; out: pods on port 8080, and port 10250, where the kubelet answers | Grafana, exposed, reaching Vault, the databases or the internet |
| `argocd` | out: HTTPS | Other namespaces reaching the repo server and its Redis |

## Architecture decisions

### MicroShift on CRC

The lab runs on MicroShift because it brings OpenShift's Routes and restricted
security context to one laptop. kind or minikube are plain Kubernetes: they do
not have the limits that the image and the charts must meet. The cost is that
the lab depends on OpenShift APIs.

### Argo CD pulls from Git, app of apps

Argo CD pulls, as a local cluster requires. A pipeline that pushes would need
cluster credentials. In exchange, Argo CD itself needs a bootstrap and a sync
by hand.

### Umbrella chart around the official one

`charts/netbox` wraps the official chart, so a chart upgrade is one dependency
version. The lab adds only its Vault objects, Route, quota and network policy.
The alternatives, a fork of that chart or hand-written manifests, are more work
to maintain. The limit is that its values decide what can be set.

### `dev` on `main`, `prod` on a release tag, synced by hand

One tag carries chart, values and image together. A migration cannot be
reverted, so an engineer chooses when `prod` changes. A branch per environment
would slowly become different from `main`. Promotion therefore takes three
steps: a tag, a pull request and a sync.

### Vault with External Secrets, secrets generated in the cluster

The secrets are generated in the cluster, so no value is in Git or on a laptop,
and a rotation needs no commit. Encrypting them in Git, with Sealed Secrets or
SOPS, was the alternative. The cost is that Vault has to run.

### Prometheus server alone, scraping annotated pods

A single Prometheus server fits the memory budget, with no operator and no
CRDs. The lab chose it over kube-prometheus-stack, and has no ServiceMonitors,
no alert rules and no node or object-state metrics.

### Policies checked in CI

The Kyverno policies run in CI, so CI stops a violation before the merge and
the cluster needs no admission controller. Kyverno could run in the cluster
instead; without it, objects created at runtime are not checked.

### Rolling web, Recreate worker

The web pod keeps serving during a release. Kubernetes recreates the worker, so
two versions of it never run on the same queue. A rolling update would allow it.
While a web rollout is stuck no worker runs.

## Limits and production

The lab accepts these limits, because it runs on one machine.

| Area | Lab limit | In production |
|---|---|---|
| **Availability and data** | One node, one replica of everything | Several nodes, `dev` and `prod` on separate clusters, PodDisruptionBudgets |
| | PostgreSQL and Valkey in the chart, no automatic backup | Managed database with backups and failover |
| | The worker has no probe: the chart gives it none, and only the smoke test sees a worker that stopped | A probe in the chart, an alert on `rq-workers-running` |
| | The readiness probe does not see the database: with PostgreSQL down the pod stays ready and the API answers `500` | A readiness check that queries the database, an alert on the API error rate |
| **Secrets** | Vault: one Raft node, its unseal key and root token in a Secret next to it | Three nodes, auto-unseal with a KMS, snapshots off the cluster |
| **Observability** | Prometheus and Grafana without volumes; no alerts: they are ready in a file that is not loaded; logs only on stdout | Persistent storage; the alerting file loaded, with a destination; central logs |
| | The Route exposes all of port 8080: anyone who reaches it can read `/metrics` | Metrics on a port the Route does not expose |
| **Network** | Traffic between pods is not encrypted, except to Vault | Istio: strict mTLS, authorization by workload identity, canary releases, traces |
| | The rules for the API server and the kubelet name a port, 6443 and 10250, not an address: on these ports a pod reaches any address | Rules with the addresses of the API server and of the nodes |
| **Delivery** | The repository URL is repeated in every Application and in three AppProjects | An app-of-apps chart or an ApplicationSet, with the URL in one place |
| | Versions updated by hand; the NetBox image is signed, but the signature is not checked at deployment | Renovate, mirrored images, signatures verified at admission |

### Platform values

The lab uses values of MicroShift on CRC. Change them first on another
platform.

| Value | On CRC | Where |
|---|---|---|
| DNS | Namespace `openshift-dns`, port 5353 | The network policy template in `charts/network-policies` |
| Router | Namespace `openshift-ingress` | `network-policies` in `apps/netbox/values.yaml`, `platform/monitoring/network-policies.yaml` |
| NetBox hosts | `netbox-<env>-netbox-<env>.apps.crc.testing` | `allowedHosts` in `apps/netbox/values-<env>.yaml` |
| Cluster context | `microshift` | `kube_context` in `bootstrap/group_vars/all.yml` |

[parts-used]: https://github.com/erre-ci/challenge/blob/main/README.md#parts-used
[tests]: https://github.com/erre-ci/challenge/blob/main/CONTRIBUTING.md#tests
