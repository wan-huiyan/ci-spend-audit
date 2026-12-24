# ci-spend-audit

A Claude Code skill for finding where your GitHub Actions minutes actually go, and cutting them without losing test coverage.

[![GitHub release](https://img.shields.io/github/v/release/wan-huiyan/ci-spend-audit)](https://github.com/wan-huiyan/ci-spend-audit/releases)
[![license](https://img.shields.io/github/license/wan-huiyan/ci-spend-audit)](LICENSE)
[![last commit](https://img.shields.io/github/last-commit/wan-huiyan/ci-spend-audit)](https://github.com/wan-huiyan/ci-spend-audit/commits)
[![python](https://img.shields.io/badge/python-3.9--3.13-yellow)](https://www.python.org/)
[![Claude Code](https://img.shields.io/badge/Claude_Code-skill-orange)](https://claude.com/claude-code)

## One command, real output

```bash
git clone --depth 1 https://github.com/wan-huiyan/ci-spend-audit.git /tmp/ci-spend-audit
python3 /tmp/ci-spend-audit/plugins/ci-spend-audit/skills/ci-spend-audit/scripts/billed_minutes.py --repo pallets/click --days 14
```

Run on the public repo [pallets/click](https://github.com/pallets/click) on 2026-12-23 ([full output](examples/pallets-click-output.txt), [one row per run](examples/pallets-click-runs.json)). Swap in your own `owner/name`; the numbers change with the day you run it.

```
pallets/click: 49 runs created in the last 14 days

workflow                               outcome       runs   billed  per run
Nightly tests                          success         14      358     25.6
Tests                                  success          8       82     10.2
Tests                                  failure          2       20     10.0
Lock inactive closed issues            success         14       14      1.0
pre-commit                             success         10       10      1.0
Graph Update: uv in /. #1774271982     success          1        1      1.0

TOTAL billed minutes in window: 485   (243/week at this rate)
At $0.006/min: $1.46/week, $6/month
```

How to read it:

- **Every job rounds up to a whole minute.** The 461 jobs in these runs took 211 minutes between them, but count as 485.
- **One workflow is most of it.** Nightly tests account for 358 of the 485 minutes.
- **The dollar lines assume Linux.** 104 of the 461 jobs ran on macOS or Windows ([runner counts](examples/pallets-click-runners.txt)), which cost more per minute.
- **This is not a bill that project paid.** Standard runners are free for public repositories. These are the minutes counted the way GitHub bills a private one. This repo is not affiliated with pallets.

Needs the [`gh` CLI](https://cli.github.com/), signed in, and Python 3.9 or newer.

## One fix, before and after

[context-police](https://github.com/wan-huiyan/context-police) is a public repo by the same author. Its workflow ran on `push` and on `pull_request`, so one commit on a pull request branch ran both test jobs twice. The fix is two lines: keep `pull_request`, and run `push` only for `main`.

```yaml
on:
  push:
    branches: [main]
  pull_request:
```

**Before**, for one commit of [pull request #16](https://github.com/wan-huiyan/context-police/pull/16), runs [51482842491](https://github.com/wan-huiyan/context-police/actions/runs/51482842491) (push) and [51482847890](https://github.com/wan-huiyan/context-police/actions/runs/51482847890) (pull request):

```
BEFORE
     1 min  (success  )    11s  test (20)
     1 min  (success  )     7s  test (22)
     1 min  (success  )     8s  test (20)
     1 min  (success  )     5s  test (22)
    ----------------------------------------------
    4 billed minutes
```

**After:** _not measured yet._ The run above had an older test set, so the fair comparison is between two commits of one later pull request that differ only in the workflow file and the changelog, and so run the same tests:

| Commit | Workflow | Jobs expected |
|---|---|---|
| `81bb1347f2e9bb4ab8879e9e837f8484c390a582` | old | 4 (two runs) |
| `5d0263482261fa33c470315c37692a9c959a8ab1` | new | 2 (one run) |

<!-- AFTER-RUNS: paste the two run_cost.py outputs here, with the run ids and the pull request number. -->

To collect them once that pull request has run both commits:

```bash
for sha in 81bb1347f2e9bb4ab8879e9e837f8484c390a582 5d0263482261fa33c470315c37692a9c959a8ab1; do
  echo "$sha"
  gh api "repos/wan-huiyan/context-police/actions/runs?head_sha=$sha" --jq '.workflow_runs[] | "\(.id) \(.event)"'
done
python3 plugins/ci-spend-audit/skills/ci-spend-audit/scripts/run_cost.py --repo wan-huiyan/context-police OLD=RUN_ID NEW=RUN_ID
```

Give `OLD=RUN_ID` once for each run of the first commit, and `NEW=RUN_ID` for the second. This repo is public, so its standard runners are free: the minutes are what a private repo would be billed. One pull request is a small sample. With the new workflow, a push to a branch with no pull request is not tested, and neither is a tag push.

## In Claude Code

Ask something like *"Our Actions bill has tripled and I need to explain it by Friday."* The skill runs the measurement above first, then works through the fixes.

## Installation

**Claude Code** (recommended), as two separate commands:

```bash
/plugin marketplace add wan-huiyan/ci-spend-audit
```

```bash
/plugin install ci-spend-audit@wan-huiyan-ci-spend-audit
```

**Git clone** (always works):

```bash
git clone --depth 1 https://github.com/wan-huiyan/ci-spend-audit.git /tmp/ci-spend-audit   # skip if you cloned it above
mkdir -p ~/.claude/skills && cp -R /tmp/ci-spend-audit/plugins/ci-spend-audit/skills/ci-spend-audit ~/.claude/skills/ci-spend-audit
```

**Cursor** (2.4+):

```bash
npx skills add wan-huiyan/ci-spend-audit --global
```

## The finding this is built around

When a CI bill gets attention, the first instinct — from the person paying, the person who owns the repo, and usually the assistant too — is **"we are running too many tests."**

In the audit this skill is built from, all 88 test modules CI ran were checked against the thing each one guards. **Zero were dead.** The 40 cheapest modules in the most expensive job cost **46 seconds between them.** Deleting all forty would have saved under a minute a run and removed forty real regression guards.

The money was in **re-reading things that did not need reading** and **runs that should never have started**. Those two categories were a **62% cut to the cost of a push** with every assertion still intact.

So this skill measures first and treats "delete tests" as the last resort, not the first idea — because it is the one change that trades money for risk.

## What You Get

- **Spend by workflow × outcome** over any window, billed the way GitHub actually bills it — per job, rounded up. That split is the diagnosis: successes, failures and superseded runs each need a different fix.
- **Per-job cost of named runs**, with the name of the failing step — the habit that stops a deliberate guard being mistaken for a breakage.
- **A fix catalogue** of 11 levers, each with the YAML, the measured saving where one exists, and the trap that makes it go wrong.
- **The traps that produce confident wrong answers** — the ones that cost this audit two wrong conclusions in a row before they were named.
- **A report structure for whoever is paying**, including the trials you rejected and why. A report containing only wins reads like advocacy.

## Typical ad-hoc approach vs. with this skill

| | Ad-hoc | With `ci-spend-audit` |
|---|---|---|
| First move | Open the billing page, look for the big number | Measure per-job billed minutes; find the concentration |
| Cost model | Sum of run durations | `ceil(seconds/60)` **per job** — a 3-second job bills a full minute |
| Where you look | The test suite, because it is the slowest thing | Whatever the measurement ranks first, which is usually not the suite |
| Dollar figure | Whatever rate you remember | The published Linux rate by default; pass `--rate` for Windows or macOS |
| A red check | A failure to investigate | Read the step name first — it may be a deliberate note |
| A cancelled job | Retry it | Read its log — a retry cannot fix an out-of-memory kill |
| Evidence | "We optimised CI" | One green run before, one green run after, same suite |

## How It Works

| Phase | What happens |
|---|---|
| **1. Measure** | `billed_minutes.py` over a stated window. Per-job ceilings, grouped by workflow × outcome. Four named traps that invalidate a measurement. |
| **2. Concentrate** | Rank workflows by billed minutes, then go one level down into the expensive job — summing setup, call *and* teardown, because a module whose cost is in a shared fixture looks free otherwise. |
| **3. Fix** | Seven ranked levers with measured savings, plus what is explicitly *not* the lever, plus the trials that were rejected on evidence. |
| **4. Verify & report** | One green run each side via `run_cost.py`. Then a five-point report ending in a date you will re-measure. |

## Key Design Decisions

**Per-job rounding is the headline fact, not a footnote.** It changes what counts as expensive. An aggregation job that collapses two checks into one status is a rounded minute on every run forever, and wall-clock thinking cannot see it at all.

**Every measured number carries the audit it came from; borrowed levers are labelled as unmeasured.** Section 11 of the fix catalogue collects the standard levers that audit never exercised — caching, job timeouts, runner OS, matrix fan-out, artifact retention — and says plainly that nothing in it is measured. Mixing a figure from a vendor page in with one you measured is how a cost report stops being believed.

**A saving that removes a guarantee is not a saving.** The skill carries an explicit rule: a cheaper workflow that no longer tests the merge candidate, a supported platform, a release configuration or a security boundary is a coverage cut wearing a saving's clothes. Moving a job from automatic to manual counts as one unless it has a named owner *and* a cadence.

**The rate is a check, not a constant.** GitHub cut every runner rate on 2026-01-01 (Linux 2-core `$0.008` → `$0.006`), which made every write-up carrying the old number 33% too expensive overnight. The skill carries the link, the scripts take `--rate`, and the OS multipliers are stated because macOS is roughly **10×** Linux and can outweigh everything else in a repo.

## Limitations

- **Single-repo.** It measures and fixes one repository deeply. For an org-wide Actions bill across many repos, see [gha-cost-audit](https://github.com/carlesandres/gha-cost-audit).
- **GitHub Actions only.** Nothing here transfers to GitLab CI, CircleCI or Buildkite without rework, though the per-job rounding idea has analogues.
- **Storage is out of scope.** Artifact and log retention is billed separately from minutes and is flagged but not measured.
- **Self-hosted runners are not modelled.** The dollar figures assume GitHub-hosted runners.
- **Reading job listings costs one API call per run.** A 14-day window on a busy repo takes a few minutes to page.
- **The measured figures come from one repository.** Quote the *shape* of each saving to other people and re-measure the size on yours.

## Dependencies

| | Required? | Without it |
|---|---|---|
| `gh` CLI, authenticated | **Required** | Both scripts exit with a message; there is no unauthenticated path to the Actions API |
| Python 3.9+ | **Required** | Scripts use only the standard library — no `pip install` |
| A repo you can read Actions data for | **Required** | `--repo owner/name` if you are not inside it |

<details>
<summary><strong>Quality checklist — what this skill guarantees</strong></summary>

- Every figure presented as measured **was** measured, in CI, and says which window it came from.
- Levers that were not exercised in the source audit are labelled as unmeasured and separated into their own section.
- Two plausible optimisations that were trialled and **failed** are written up with numbers, because a report of only wins is not credible.
- Every fix carries its trap, including the three that silently produce a broken gate: a skipped job reporting as *passed* to a required check, a filtered-out required check reporting as *pending* forever, and the push/ready race that can leave no run of the suite at all.
- The dollar rate carries its source link rather than being asserted from memory.

</details>

## Related Skills

- [gha-cost-audit](https://github.com/carlesandres/gha-cost-audit) — org-wide, multi-repo Actions cost sweeps. Broader than this; less depth per repo.
- [thirtytwo](https://github.com/JeremyKuhne/thirtytwo) (`.agents/skills/github-actions-cost-optimization`) — the governance framing for cost changes. The coverage-preservation rule in this skill comes from there.
- [skill-anonymizer](https://github.com/wan-huiyan/skill-anonymizer) — used to scrub this skill before publishing.

## Version History

- **1.0.0** (2026-09-22) — first release. Four-phase method, 11-lever fix catalogue, two bundled scripts, coverage-preservation rules, 2026 runner rates.

## License

MIT
