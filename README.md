# NetBox on MicroShift

[![validate](https://github.com/erre-ci/challenge/actions/workflows/validate.yml/badge.svg?branch=main)](https://github.com/erre-ci/challenge/actions/workflows/validate.yml)
[![NetBox image](https://github.com/erre-ci/netbox/actions/workflows/build-image.yml/badge.svg?branch=main)](https://github.com/erre-ci/netbox/actions/workflows/build-image.yml)
[![License](https://img.shields.io/github/license/erre-ci/challenge)](LICENSE.txt)
[![Architecture: arm64](https://img.shields.io/badge/arch-arm64-blue)](#prerequisites)
[![AI assistance: Claude](https://img.shields.io/badge/AI_assistance-Claude-D97757)](docs/AI-USAGE.md)

A platform engineering lab that runs NetBox with GitOps on a local MicroShift
cluster. Use it to deploy a NetBox image, find out why a release failed, and
roll back.

If you only want to install the lab, follow the [Quick start](#quick-start).
For the full release scenario, follow the [Demo](docs/DEMO.md).

> [!WARNING]
> Built for arm64, on macOS (Apple Silicon) or Linux. **Not for production.**

![The lab: delivery from Git, the platform services and NetBox on MicroShift](docs/images/how-it-works.svg)

## Table of contents

- [Highlights](#highlights)
- [Overview](#overview)
- [Quick start](#quick-start)
- [Usage](#usage)
- [Directory structure](#directory-structure)
- [Documentation](#documentation)
- [Feedback and contributing](#feedback-and-contributing)
- [License](#license)

## Highlights

- **GitOps:** Git stores the desired state of the cluster; Argo CD deploys the
  lab from this repository, itself included
- **Environments:** `dev` follows `main`; `prod` runs a release tag promoted by
  pull request
- **Security:** secrets only in Vault, and one network policy per namespace
  that denies traffic by default
- **Observability:** NetBox metrics in Prometheus and Grafana, logs in JSON
- **Automation:** GitHub Actions renders and checks every pull request and
  every push to `main`; the pipeline of the NetBox fork builds, scans and
  signs the image

> [!NOTE]
> `prod` is off by design: the lab runs one NetBox environment at a time.

## Overview

[NetBox](https://github.com/netbox-community/netbox) is a source of truth for
network infrastructure: open source, maintained by NetBox Labs under the Apache
2.0 license. It models data center assets (DCIM) and IP address space (IPAM):
what exists, where it is, how it is connected and which addresses it uses.

Other teams do not log in to a device to change it. They write to NetBox
through its REST API and read it the same way or with GraphQL, by hand or from
automation such as Ansible and Terraform. That is the scenario of the
challenge: one team runs a service that the other teams use for their
operational requests.

### Why not Online Boutique?

Online Boutique is the reference application of the challenge. It has eleven
stateless microservices that talk over gRPC, and a Redis cart. A stateless
service keeps no data, so it is simple to operate: to fix a failed release,
you deploy the previous version.

NetBox has only four parts and no gRPC, but it keeps state. After deployment,
engineers must migrate and back up its database, run a job queue with
background workers, and manage seven secrets. A release can change the
database, so a rollback needs a plan.

NetBox also meets the requirements of the challenge for the workload:

- an official Helm chart, used here as a dependency
- configuration from a ConfigMap and a Secret
- health checks and Prometheus metrics
- a REST API to call in the demo

JSON logs are the one exception: upstream NetBox does not have them, and the
fork adds them.

### Parts used

| Component | Role | Environments |
|---|---|---|
| Web (Django, Granian) | REST and GraphQL API, UI, `/metrics`, health checks | `dev`, `prod` |
| Worker (RQ) | Background jobs from the Valkey queue | `dev`, `prod` |
| PostgreSQL | The database, migrated by the web pod when a release needs it | `dev`, `prod` |
| Valkey | Cache and job queue | `dev`, `prod` |

The lab uses a custom image, built from the fork
[erre-ci/netbox](https://github.com/erre-ci/netbox). The image runs as
non-root on OpenShift. See
[the diff](https://github.com/erre-ci/netbox/compare/v4.7.6...main) between
the fork and upstream NetBox.

Not used: LDAP and SSO, email, plugins.

## Quick start

### Prerequisites

- Git and GNU Make (on macOS, the Xcode Command Line Tools)
- [CRC](https://console.redhat.com/openshift/create/local) 2.65.0, and the pull
  secret from the same page: `crc start` asks for it
- [Helm](https://helm.sh/docs/intro/install/) 4.3.2
- [Python](https://www.python.org/downloads/) 3.13

Optional:

- [Docker](https://docs.docker.com/get-started/get-docker/) with Buildx, only
  to build the image locally
- [GitHub CLI](https://cli.github.com/) (`gh`), to open and merge pull requests
  from the terminal

The lab needs an arm64 machine, with 4 CPUs, 8 GiB of memory and 31 GiB of
disk to run one NetBox environment.

### Installation

1. Start the cluster:

    ```bash
    crc config set preset microshift
    crc config set cpus 4
    crc config set memory 8192
    crc config set disk-size 31
    crc setup && crc start && eval "$(crc oc-env)"
    ```

2. Clone the repository:

    ```bash
    git clone --recurse-submodules https://github.com/erre-ci/challenge.git && cd challenge
    ```

3. Install Argo CD, which then deploys the lab from Git:

    ```bash
    python3.13 -m venv .venv && source .venv/bin/activate
    make deps argocd
    ```

    `make argocd` always uses the `microshift` context that CRC creates
    (`kube_context` in `bootstrap/group_vars/all.yml`), even when another
    context is current.

4. Wait until `oc -n argocd get application argocd` shows the Application. An
    Application is the Argo CD object that deploys one part of the lab; `root`
    creates this one.

5. Sync it by hand, on the first installation only. A sync applies what Git
    says: this one applies the network policy of the `argocd` namespace.
    [Upgrade Argo CD](docs/RUNBOOK.md#upgrade-argo-cd) explains the command.

    ```bash
    oc -n argocd patch application argocd --type merge \
      -p '{"operation":{"initiatedBy":{"username":"engineer"},"sync":{"syncOptions":["ServerSideApply=true"]}}}'
    ```

6. Check the result. The lab is ready when the first command shows every
    Application `Synced` and `Healthy` and the second prints
    `netbox-dev ok on <commit>`. If not, wait and run them again: the cluster
    pulls the images and NetBox migrates the database.

    ```bash
    oc -n argocd get applications
    make smoke
    ```

### Remove the lab

`crc stop` stops the cluster and keeps its data; `crc delete` removes it.

## Usage

After the installation, NetBox answers on its Route, the OpenShift object that
makes it reachable from outside the cluster. Print the Route and the password
of the `admin` user:

```bash
oc -n netbox-dev get route netbox-dev
oc -n netbox-dev get secret netbox-secrets -o jsonpath='{.data.password}' | base64 -d
```

Add the cluster to the inventory: the node, the networks, the Services and the
container images of their pods.
[Record the cluster in NetBox](docs/RUNBOOK.md#record-the-cluster-in-netbox)
has the details.

```bash
make inventory
```

Log in as `admin` to see the result on the home page:

![NetBox home page on dev after make inventory: the cluster, the exposed Services, the images of the pods behind each](docs/images/netbox-home.png)

Check that `dev` is in sync and that its API answers with a running worker:

```bash
make smoke
```

Build the image locally, with Docker, and run its check; the lab itself pulls
the published one:

```bash
make image
```

## Directory structure

```text
.
├── .claude/                # Rules for AI agents: AGENTS.md, and CLAUDE.md that imports it
├── .github/crd-schemas/    # Local schemas used by kubeconform
├── .github/workflows/      # CI: validate and lint on pull requests and on main
├── Makefile                # make deps, argocd, lint, docs, image, smoke, inventory
├── mkdocs.yml              # The documentation site, built from docs/, the README and CONTRIBUTING.md
├── mkdocs_hooks.py         # Adds the README and CONTRIBUTING.md to the site
├── bootstrap/              # Ansible, run by make: installs Argo CD
├── argocd/
│   ├── root.yaml           # Root Application: syncs everything in argocd/
│   ├── projects/           # AppProjects: what each group may deploy
│   ├── applications/       # One Application per component
│   └── disabled/           # Prod Application, while prod is off
├── charts/
│   ├── netbox/             # NetBox umbrella chart
│   ├── network-policies/   # Default-deny policy for a namespace
│   └── vault-secrets/      # Secrets generated in Vault, copied into a Secret
├── platform/               # Values of Argo CD, Vault, External Secrets, Prometheus, Grafana
├── apps/netbox/            # NetBox values, shared and per environment
├── netbox/                 # The NetBox fork, a submodule at the commit of the image in use
├── policies/               # Kyverno policies, checked by CI
├── scripts/                # Smoke test, prod sync, NetBox inventory
├── docs/                   # Architecture, runbook, demo, Krateo, AI usage
└── CONTRIBUTING.md         # Workflow and tests
```

## Documentation

- [Architecture](docs/ARCHITECTURE.md): components, flows, decisions, security,
  limits
- [Runbook](docs/RUNBOOK.md): incidents, troubleshooting, maintenance, tasks
- [Demo](docs/DEMO.md): a guide to test the lab, in the eleven steps of the
  challenge
- [Krateo evaluation](docs/KRATEO.md): a design for self-service, with a NetBox
  on each edge site
- [AI usage](docs/AI-USAGE.md): which models were used and for what

The same pages also build with MkDocs: see
[Documentation site](CONTRIBUTING.md#documentation-site).

## Feedback and contributing

Open an [issue](https://github.com/erre-ci/challenge/issues) for
questions and problems. Pull requests are accepted when their checks are green:
[Contributing](CONTRIBUTING.md) has the workflow and the tests.

## License

[Apache-2.0](LICENSE.txt) © erre-ci
