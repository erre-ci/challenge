# AI usage

I used AI as a lever, not as the author: I kept the ideas, the design and the
tests, and the AI wrote and reviewed code under my control.

I broke the challenge into tasks, defined the checks for each one, and designed
and implemented the main structure of the lab. Opus reviewed my changes during
development. I decided which suggestions to apply. I used Opus to generate the
NetBox inventory script and draft the documentation, and AI to draw the diagrams
from my draw.io sketches. Fable reviewed the completed lab, ran tests, and
applied fixes. I personally reviewed every change, including the AI-generated
code and fixes. I tested the implementation and the runbook procedures on the
`dev` cluster myself.

| Tool or model | Used for |
|---|---|
| Claude Code | The tool I worked in: the coding agent of Anthropic, in the terminal |
| Claude Opus 5.5 (`claude-opus-5-5`) | Reviewed my changes during development; wrote the inventory script and the documentation drafts |
| Claude Fable 5.2 (`claude-fable-5-2`) | Review, tests and fixes of all of it, at the end |

## Method

1. **Analyse the challenge.** I asked the AI to read the challenge and list what
    it asks and what it weighs. Diagnosis and operations are 38% of the weight,
    so the runbook had to be tested, not only written.
2. **Reduce it to an outline with checkpoints.** Each point of the outline has a
    checkpoint: a command or a result that shows the point is done, such as
    `make lint`, green CI on the pull request or `make smoke` on the cluster.
3. **Go top down, to simple problems.** I split each point until a problem was
    small enough for one change and one check.
4. **Write every prompt against AI slop.** AI slop is output that looks right
    but is empty or wrong. Every prompt asked for the same things: say what you
    observed and what you only read, remove filler and repeated text, keep only
    what was tested. One line from a review prompt: "Distinguish behavior
    observed during execution from conclusions reached by reading the code."
5. **Review each change with Opus.** I asked Opus to review one change at a time.
    At each checkpoint I decided which review findings to act on.
6. **Review and test with Fable at the end.** When the lab was complete, Fable
    reviewed every file, tested the procedures on `dev` and fixed what it found.
7. **Keep the rules in the repository.** `.claude/AGENTS.md` gives the AI the
    principles of the lab, the checks to run before a pull request, the actions
    that need my approval and the mistakes already made.

## Where the AI helped

- **Analysis:** the AI reviewed the repository file by file. I kept the findings
  that I could reproduce with a command. I corrected one that said a Service has
  an image version: a Service has none. The value: defects were found and proven
  before the delivery.
- **Implementation:** Opus wrote all of `scripts/netbox-inventory.py`. I took
  the pods out of the inventory, because their addresses change at every
  rollout. A second run reports every object as unchanged. The value: one
  command, `make inventory`, records the cluster in NetBox.
- **Operations:** the AI proposed `oc rollout status` to follow a release. The
  command returned before the worker was ready, so the runbook repeats the smoke
  test instead. The value: a release counts as done only when the API answers
  with a running worker. The example below is a second case.
- **Documentation:** Opus drafted the pages from my notes during development and
  from the code reviews. The AI drew the diagrams from my draw.io sketches.
  Generated text repeats itself, so the pages took several review passes. I
  removed the runbook steps that were never tested. The value: the runbook says
  what was tested on `dev` and what was not.

## One example

- **Input:** I asked how NetBox fails when the database stops.
- **Reasoning:** Claude read the probes of the web pod and concluded that the
  readiness probe would fail without the database.
- **Output:** it said that the web pod would become unready.
- **Check:** I stopped the database on `dev` and looked at the pod. It stayed
  ready, and the API answered `500`.
- **Value:** the runbook records what I saw, not what the AI expected. An
  engineer now knows that a ready pod does not prove that the database works.

## Limits and controls

- The AI does not know the state of the cluster: I ran a command to prove
  each conclusion.
- I put no secret in a prompt.
- The AI merged, deleted or acted on the cluster only when I asked.
- Every commit on `main` passed CI.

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

## Final review

I also asked Claude Fable 5.2 to score the repository as a reviewer would. The
same AI worked on the repository, so the scores are a self-assessment. The
scores were given before the last changes to the documentation.

| Score | Result | Progress |
|---|---|---|
| Challenge, with the weights of the challenge | 84/100 | ![84 of 100](images/score-challenge.svg) |
| Engineering quality | 84/100 | ![84 of 100](images/score-engineering.svg) |
