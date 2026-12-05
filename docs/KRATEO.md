# Krateo evaluation

Krateo is an open-source platform for self-service: a team requests a service
from a form, and Krateo creates it from a template. The scenario here: a company
opens construction sites, such as a barracks or a new building. Each site gets a
portable arm64 system that runs Kubernetes and its own NetBox.

> [!NOTE]
> This page describes a design: nothing on it is installed in the lab.

![One Krateo at the head office, one template, a NetBox on each of two edge sites](images/krateo-edge.svg)

## How the design would work

1. An engineer at the head office asks for a site, with a form in the Krateo
    portal.
2. Krateo turns the request into one Argo CD Application, from a template that
    is the same for every site. The Application has the NetBox chart of this
    repository as its source and the site's cluster as its destination.
3. Argo CD deploys NetBox on the site, as it does for `dev` in this lab.

The template is the golden path, the standard way that the platform team
supports. Every site gets the database, the cache, the worker, the secrets
from its Vault and the Route or Ingress.

## What a request sets

| Parameter | What it decides |
|---|---|
| Site name | The service name, the namespace, the host name and the Vault path |
| Tier | Resources and quota |
| Owner | Who is responsible for the site |

The platform fixes the rest: the repository and the release, the image, the
environment settings, the probes, the security context and the network policy.

## What Krateo would own

| Part | With Krateo |
|---|---|
| Kubernetes components | One object per site, the Argo CD Application; Argo CD, External Secrets and Vault create the rest |
| Pipelines | None: the CI of this repository and the pipeline of the fork stay as they are |
| Database and cache | Part of every site, from the chart; not a separate request |
| External services and cloud resources | None on a site; a managed PostgreSQL would be a second template |

## Adoption

With Krateo, the platform team reviews one chart instead of every
installation. The cluster of the site must first be registered in the Argo CD
of the head office. Its Vault needs a role and a policy for the new NetBox.
Two things can go wrong: the APIs of Krateo can change between releases, and
the network connection to a site can fail while the head office deploys.

The decision is to adopt Krateo later. This page is the blueprint. A proof of
concept with two sites is designed but not run: the lab has one cluster, and
each site needs its own. Adoption comes after the proof of concept, when a
second site exists.
