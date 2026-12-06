# NetBox lab: working rules

Read the [README](../README.md), the [Architecture](../docs/ARCHITECTURE.md),
the [Runbook](../docs/RUNBOOK.md) and [Contributing](../CONTRIBUTING.md)
before you propose a change.

## What this repository is

NetBox on MicroShift (CRC), deployed by Argo CD from `main`. `dev` follows
`main`; `prod` is off and follows a release tag. `netbox/` is the NetBox fork as
a submodule: change the fork in its own repository, never here.

## Principles

- Git is the source of truth. A lasting change is declarative and reaches the
  cluster through a pull request; imperative commands are for inspection and
  diagnosis.
- Make the smallest change that keeps the lab's behaviour. Trace a manifest to
  what consumes it before editing it.
- Every step is idempotent: a second run changes nothing. Ansible uses
  dedicated modules, not `command` or `shell`.
- Cluster images by explicit release tag; a digest only for a tag that moves.
  The images of the CI keep tag and digest.
- Every container runs non-root with CPU and memory requests and limits.
  Credentials never enter Git.
- Keep a comment only when it explains a choice the code does not.

## Before a pull request

`make lint` runs the checks of the `lint` job of CI, including a render of the
NetBox chart with the `dev` and the `prod` values. Only CI checks that the
submodule `netbox/` is at the fork's tag.

```bash
make lint
```

When values or templates change, render the chart and compare it with the
render of `main`:

```bash
helm template netbox-dev charts/netbox -f apps/netbox/values.yaml -f apps/netbox/values-dev.yaml
```

Say which checks ran and which could not.

## Ask first

- Merging, tagging, promoting, deleting.
- Anything that acts on the cluster: a sync, a scale, a rotation, a restore.
- Anything published outside this repository: a tag or a pull request in the
  fork, a ruleset.

## What already went wrong

- **zsh:** `status` and `path` are special variables. `read -p` gives an error
  and an empty value. An interactive zsh takes a `#` comment as a command. A
  snippet that uses any of them fails on macOS.
- **Manual syncs:** a sync started by hand takes neither the sync options nor
  the retry of the Application. Use `scripts/sync-prod.sh`, or repeat them.
- **Behaviour read in a manifest, not tested:** it may be wrong. Run it on
  `dev` before it enters the docs: the readiness probe does not see the
  database, and Valkey restarts by itself on a new password.
- **Image tag and submodule:** `netbox.image.tag` and `netbox/` must point at
  the same fork tag; CI checks it.
- **Secrets:** read them into variables and print lengths or hashes, never
  values.
