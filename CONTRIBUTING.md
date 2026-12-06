# Contributing

## Workflow

1. Change the files on a branch from `main`.
2. Open a pull request: the checks below must pass before the merge.
3. After the merge, Argo CD syncs `dev` and the shared services. When the change
    touches Argo CD itself, sync it by hand, as in [Upgrade Argo
    CD](docs/RUNBOOK.md#upgrade-argo-cd). `prod` changes only through a
    promotion pull request, as in [Promote](docs/RUNBOOK.md#promote).

## Tests

Every pull request, and every push to `main`, runs two jobs:

- `validate`: argocd-diff-preview starts Argo CD in a temporary cluster and
  renders every Application that follows `main`. Then kubeconform and the
  Kyverno policies check the manifests. `prod` follows a tag, so CI renders and
  checks it on every push to `main`, and in a pull request only when the pull
  request changes its Application, such as a promotion
- `lint`: ShellCheck and Ruff on `scripts/`; Ansible Lint on `bootstrap/`,
  with its playbook syntax check; yamllint, and actionlint on the workflow; a
  test that renders the NetBox chart with the `dev` and the `prod` values;
  PyMarkdown and a strict build of the documentation site; and, in CI only, a
  check that the submodule `netbox/` is at the commit of the fork's tag

Run the checks of the `lint` job locally from the repository root, with
ShellCheck and actionlint installed and the Python 3.13 virtual environment
active. With Helm 3, add the chart repository first:
`helm repo add netbox https://charts.netbox.oss.netboxlabs.com/`.

```bash
python -m pip install -r bootstrap/requirements-lint.txt -c bootstrap/constraints.txt
(cd bootstrap && ansible-galaxy collection install -r requirements.yml)
make lint
```

On a running cluster, `make smoke` checks the NetBox API.

kubeconform takes the schemas it does not find online from
`.github/crd-schemas/`. When you upgrade the Bank-Vaults operator, regenerate
the Vault schema from the CRD in its chart, with `scripts/openapi2jsonschema.py`
of [kubeconform](https://github.com/yannh/kubeconform). The Route schema comes
from `v1` of the cluster's CRD (`oc get crd routes.route.openshift.io -o json`)
without its `allOf` rules, which need the defaults the API server adds.

## Documentation site

The pages in `docs/` are also an MkDocs site, set up in `mkdocs.yml`. The README
is its home page, and this page is in its menu. With the same virtual
environment, from the repository root, `make docs` serves a preview at
`http://127.0.0.1:8000` and reloads it on every change. `mkdocs build` writes
the site to `site/` and stops on any warning.
