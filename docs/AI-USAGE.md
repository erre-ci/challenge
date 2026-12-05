# AI usage

I used AI as a lever, not as the author: I kept the ideas, the design and the
tests, and the models wrote and reviewed code under my control.

| Tool or model | When | Used for |
|---|---|---|
| Claude Code | The whole project | The tool I worked in: the coding agent of Anthropic, in the terminal |
| Claude Opus 5.5 (`claude-opus-5-5`) | From 28 November | My technical reviewer: read the challenge with me and reviewed each of my changes. It also wrote `scripts/netbox-inventory.py` and the first drafts of the documentation |
| Claude Fable 5.2 (`claude-fable-5-2`) | Final review, from 2 December | Reviewed every file, tested the procedures on `dev`, fixed what it found, added the `release` field of `v4.7.6-lab.2` and drew the diagrams from my draw.io sketches |

## How I worked

1. **Plan.** I read the challenge with Opus. Diagnosis and operations are 38%
    of the weight, so the runbook had to be tested, not only written. I already
    knew NetBox and its parts, so I did not use a model to learn the
    application: I checked its behaviour on `dev` instead, as in
    [One example](#one-example). I wrote a plan where every point has a check
    that shows it is done: `make lint`, green CI or `make smoke`.
2. **Set the rules.** I defined the best practices that both models had to
    follow, in `.claude/AGENTS.md`. For example, every step is idempotent:
    running it again changes nothing. Argo CD applies the state that Git
    describes, Ansible uses dedicated modules and never `command` or `shell`,
    and a second `make inventory` reports every object as unchanged. The
    linters of `make lint` (Ansible Lint, yamllint, ShellCheck, Ruff,
    actionlint, PyMarkdown) and the Kyverno policies of CI check the rules. A
    change that breaks them does not reach `main`.
3. **Build.** I designed and built the structure of the lab, one small change
    at a time. Opus acted as my technical reviewer: it reviewed each change,
    and I chose which findings to apply.
4. **Review and test.** At the end, Fable reviewed every file, tested the
    procedures on `dev` and fixed what it found. I checked every fix and ran
    the runbook procedures on `dev` myself.
5. **Control the output.** Every prompt was written against AI slop: output
    that looks right but is empty or wrong. It asked the model to say what it
    observed and what it only read, and to keep only what was tested.
    [One prompt](#one-prompt) is a full example.

## Where the models helped

For each area: what the model did and what I did.

- **Technical review, with Opus.** Opus reviewed each of my changes. I chose
  which findings to apply. Value: problems were found one change at a time,
  while the lab was being built.
- **Implementation, with Opus.** Opus wrote `scripts/netbox-inventory.py`. I
  took the pods out of the inventory, because their addresses change at every
  rollout. Value: one command, `make inventory`, records the cluster in
  NetBox.
- **Operations, with Opus.** Opus proposed `oc rollout status` to follow a
  release. I saw that it returned before the worker was ready, so I used the
  smoke test instead. Value: a release counts as done only when the API
  answers with a running worker.
- **Documentation, with Opus and Fable.** Opus drafted the pages from my notes
  and the code reviews. Fable drew the diagrams from my draw.io sketches. I
  removed repeated text and every runbook step that was not tested.
- **Final review, with Fable.** Fable reviewed the repository file by file. I
  kept only the findings that I could reproduce with a command, and I corrected
  a wrong one: a Service has no image version. Value: defects were found and
  proven before the delivery.

The models saved time where the work was long but easy to check: the inventory
script, the first drafts of the pages and the file-by-file review. I spent that
time on the design and on the tests.

## One example

A second case from operations, from the question to the check:

- **Input:** I asked Fable how NetBox fails when the database stops.
- **Reasoning:** Fable read the probes of the web pod and concluded that the
  readiness probe would fail without the database.
- **Output:** the web pod would become unready.
- **Check:** I stopped the database on `dev`. The pod stayed ready, and the API
  answered `500`.
- **Value:** the runbook records what I saw, not what the model expected. A
  ready pod does not prove that the database works.

## One prompt

A prompt for a full review of the repository. It works because it:

- gives the goal and the requirements
- names the scope: every file, documentation included
- says what to check in the code and in the documentation
- says what counts as a high impact
- asks for evidence for every finding: file, line, cause, fix, check
- asks the model to try to prove each finding wrong before it reports it
- separates what was run from what was only read

```text
This repository answers a technical challenge. The attached PDF is the source
of the requirements. Review the entire repository file by file, including its
documentation. Read the current working tree, including uncommitted changes
and non-ignored untracked files. Account separately for generated files,
vendored dependencies, binaries, and files you could not read.

For each source file, check its behavior against its callers and tests. For
each documentation file, verify its commands, paths, prerequisites,
configuration keys, defaults, examples, diagrams, and expected results against
the implementation. Check whether a reader can follow each documented
procedure in order. When code and documentation disagree, cite both locations.
If the intended behavior is unclear, state what needs clarification.

Rank findings by impact: first what breaks a requirement of the PDF or a
documented procedure, then what gives a wrong result, then style. For
each finding, give the file and line, the condition that exposes the issue,
its consequence, the smallest correction, and how to verify it. Before you report
a finding, try to prove it wrong, and report only the findings that survive.
Run relevant local checks where possible and distinguish observed results
from conclusions based on reading. For documentation fixes, provide the exact
replacement wording in English.

End with a compact file-by-file coverage list, the checks you ran, and
anything you could not verify. Keep the review read-only.
```

## Limits and controls

- Neither model knows the state of the cluster: I ran a command to prove each
  conclusion.
- I put no secret in a prompt.
- Opus and Fable merged, deleted or acted on the cluster only when I asked.
- CI checks every pull request and every push to `main`: lint, render and
  policies.

## Deliverables of the challenge

- ✅ Public repository with the fork and its changes
- ✅ README section on the choice of the application
- ✅ README with prerequisites, build, deploy, test and demo
- ✅ Dockerfile and configuration files
- ✅ Kubernetes manifests and Helm charts
- ✅ CI pipeline
- ✅ Architecture page with a diagram
- ✅ Runbook for checks, troubleshooting and rollback
- ✅ Krateo evaluation
- ✅ Section on the use of AI
- ✅ Automation scripts
