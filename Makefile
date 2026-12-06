SHELL := /bin/bash
.DEFAULT_GOAL := help

# Run deps before argocd, also with make -j.
.NOTPARALLEL:

ARGS ?=
REQUIRE_MAIN ?= yes
ENV ?= dev
ACTIONLINT ?= actionlint
IMAGE ?= netbox:test
PLATFORM ?= linux/arm64
DOCS := README.md CONTRIBUTING.md .claude/AGENTS.md docs

.PHONY: help deps argocd lint docs image smoke inventory

help:
	@echo "make deps    Install the Ansible dependencies"
	@echo "make argocd  Install or upgrade Argo CD, which installs the lab"
	@echo "make lint    Run the checks of the lint job"
	@echo "make docs    Preview the documentation site at http://127.0.0.1:8000"
	@echo "make image   Build the NetBox image locally and run its check"
	@echo "make smoke   Run the smoke test on dev"
	@echo "make inventory  Record the cluster in NetBox: node, networks, namespaces, Services, pod images"
	@echo 'Options: ARGS="-v --check" REQUIRE_MAIN=no ENV=prod IMAGE=netbox:test PLATFORM=linux/arm64'

deps:
	cd bootstrap && pip install -r requirements.txt -c constraints.txt && ansible-galaxy collection install -r requirements.yml

# Argo CD deploys origin/main: the bootstrap must install it with the same files.
argocd:
ifeq ($(REQUIRE_MAIN),yes)
	@git fetch --quiet origin main && test -z "$$(git status --porcelain)" && \
	  test "$$(git rev-parse HEAD)" = "$$(git rev-parse FETCH_HEAD)" || \
	  { echo "Use a clean checkout of origin/main. To test a branch on purpose, set REQUIRE_MAIN=no." >&2; exit 1; }
endif
	cd bootstrap && ansible-playbook $(ARGS) argocd.yml

# The checks of the lint job of the CI, which calls this target. The job also checks the netbox submodule against the fork's tag.
lint:
	cd bootstrap && ansible-lint
	yamllint --strict .
	shellcheck scripts/*.sh
	ruff check --no-cache --select E,F,W,B,UP,SIM,C4 --line-length 160 scripts mkdocs_hooks.py
	pymarkdown --config .markdown-lint.yml scan $(DOCS)
	$(ACTIONLINT)
	helm dependency build charts/netbox >/dev/null
	for env in dev prod; do helm template netbox-$$env charts/netbox -f apps/netbox/values.yaml -f apps/netbox/values-$$env.yaml >/dev/null || exit 1; done
	mkdocs build

docs:
	mkdocs serve

# The build and the check of the fork's pipeline; the check needs no database.
image:
	docker buildx build --platform $(PLATFORM) -t $(IMAGE) --load netbox
	docker run --rm -e DEBUG=true -e SECRET_KEY="dummyKeyWithMinimumLength-------------------------" \
	  --entrypoint /opt/netbox/venv/bin/python $(IMAGE) /opt/netbox/netbox/manage.py check

smoke:
	scripts/netbox-ok.sh $(ENV)

inventory:
	scripts/netbox-inventory.py $(ENV)
