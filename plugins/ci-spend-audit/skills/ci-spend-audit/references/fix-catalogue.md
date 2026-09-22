# Fix catalogue

Each fix carries the measured saving from the audit this skill is built from, the
change itself, and the trap that makes it go wrong. Savings are specific to that
repo — quote the *shape* of the saving to other people, and re-measure the size.

**Contents**

1. [Scanners reading files nobody tracks](#1-scanners-reading-files-nobody-tracks)
2. [Re-reading full history when only the diff matters](#2-re-reading-full-history-when-only-the-diff-matters)
3. [Runs a newer push already superseded](#3-runs-a-newer-push-already-superseded)
4. [The full suite on draft pull requests](#4-the-full-suite-on-draft-pull-requests)
5. [Rounded-minute jobs that produce nothing required](#5-rounded-minute-jobs-that-produce-nothing-required)
6. [Repeated expensive setup inside one job](#6-repeated-expensive-setup-inside-one-job)
7. [Tests that exist but never run](#7-tests-that-exist-but-never-run)
8. [Path filters](#8-path-filters)
9. [Jobs killed for memory](#9-jobs-killed-for-memory)
10. [Trials that were rejected on evidence](#10-trials-that-were-rejected-on-evidence)
11. [Standard levers this audit never exercised](#11-standard-levers-this-audit-never-exercised)

---

## 1. Scanners reading files nobody tracks

**Measured: 67% of one scanner's entire input.**

A secret scanner was ingesting a generated output directory that `.gitignore` had
excluded a month earlier. Ignoring a path stops git tracking *new* content; it
does nothing about what is already in history, and nothing about a tool that
walks the working tree.

Find out what your scanner actually reads before concluding it is slow. For
anything that reads `git log -p`, the quantity is **patch volume**, not tree size:

```bash
git log -p --all -- . | wc -l                     # everything it reads
git log -p --all -- path/you/suspect | wc -l      # what one path contributes
```

**Trap:** the fix belongs wherever the tool takes its scope — a workflow-level
pathspec, or the tool's own config. Putting it in `.gitignore` again does nothing.

---

## 2. Re-reading full history when only the diff matters

**Measured: 8 minutes to 59 seconds.**

A secret scan on a pull request re-read the whole repository history on every
push. What a pull request needs is the commits *it adds*. Scope the scan to the
range:

```yaml
- name: Checkout
  uses: actions/checkout@v4
  with:
    fetch-depth: 0          # the range needs real history, not a shallow clone

- name: Scan only what this pull request adds
  env:
    LOG_OPTS: ${{ github.event_name == 'pull_request'
      && format('{0}..{1}', github.event.pull_request.base.sha, github.sha) || '--all' }}
  run: gitleaks detect --log-opts="$LOG_OPTS"
```

**Traps:**

- ⚠️ **The GitHub expression fallthrough.** `cond && 'A' || 'B'` returns `'B'`
  whenever `'A'` is falsy — so an empty string, `'0'` or `'false'` silently takes
  the wrong branch. Write the truthy side so it cannot be falsy.
- Keep a **full scheduled sweep** (weekly is fine). The range scan covers what
  each pull request adds; it is not a substitute for periodically reading
  everything, and the two answer different questions.
- Verify the range scan still catches a secret that was **added and then removed**
  within the pull request. If it does not, you have scoped to the diff of the tips
  rather than the commits.

---

## 3. Runs a newer push already superseded

**Measured: 58% of pull-request minutes in the week before the fix.**

The highest-value change in most active repos, and it costs nothing:

```yaml
concurrency:
  group: ${{ github.workflow }}-${{ github.event.pull_request.number || github.ref }}
  cancel-in-progress: true
```

**Traps:**

- A cancelled run **still bills for the minutes it ran** before dying. Cancelling
  is cheaper than completing, not free — so this caps waste rather than removing it.
- Include `github.ref` in the key so pushes to the default branch group per-branch
  rather than cancelling each other's unrelated runs.
- On a workflow whose value *is* its per-commit record (a deploy, a release
  attestation), cancelling loses history. Check what reads the run before adding it.
- ⚠️ **Do not assume this is a saving on a workflow where runs rarely overlap.**
  On one workflow only 8 of 173 runs were superseded — 16 billed minutes over two
  weeks. It was still worth adding for correctness, but presenting it as a saving
  would have been wrong. Measure overlap before claiming the number.

---

## 4. The full suite on draft pull requests

**Measured: 26 billed minutes to 1 per push.**

Let people push freely while a branch is in progress, and run the expensive suite
only when it is ready:

```yaml
jobs:
  test:
    steps:
      - name: Draft pull request — the suite runs when it is marked ready
        if: github.event.pull_request.draft == true
        run: |
          echo "Draft pull request: the test suite did not run."
          echo "Mark it ready for review and the suite runs on this same commit."
          exit 1
```

and on the non-required scan jobs, skip outright:

```yaml
if: github.event.pull_request.draft != true
```

**Traps:**

- ⚠️ **It must FAIL, not skip, on anything that is a required check.** GitHub
  reports a skipped job as **passed** to branch protection, so a skipping guard
  means a draft can be marked ready and merged with the suite never having run.
  Failing is what makes the state honest.
- ⚠️ **Tell everyone the red check is a note.** It renders exactly like a real
  failure. Put the explanation in the step *name*, so it is visible in the checks
  list without opening the log, and write it in the contributing guide.
- ⚠️ **Push, wait for the push's run to appear, then mark ready.** Doing both
  within a few seconds races: the push's run can be created *after* the ready run
  and still carry `draft: true`, cancelling the real run and leaving no run of the
  suite at all. The tell is a run on your head commit that goes red in seconds
  after you marked it ready. The fix is any new push, or toggling draft again.

---

## 5. Rounded-minute jobs that produce nothing required

**Measured: ~330 minutes a week.**

A job existed to aggregate two other checks into a single status. Branch
protection referenced the two underlying checks directly and had never referenced
the aggregate. It billed a rounded-up minute on every run to produce something
nothing read.

Audit for these:

```bash
gh api repos/OWNER/NAME/branches/main/protection --jq '.required_status_checks.contexts'
```

Anything billing a minute per run that is not in that list, not a deploy, and not
read by a human is a candidate. This is the category that per-job rounding
creates and that wall-clock thinking hides entirely.

---

## 6. Repeated expensive setup inside one job

**Measured: one step from 797s to 240s.**

Three test steps each re-extracted the same multi-megabyte artefact once per
test. The fix is an ordinary session-scoped fixture holding the shared read.

**Traps:**

- ⚠️ **Size it by instrumenting, not by guessing.** Some tests legitimately mutate
  the corpus and must recompute their own copy; a shared fixture cannot serve
  them. Quoting a projected number is how a 385s test becomes a 300s test that
  someone reports as "the fix did not work". Instrument the shared-versus-private
  split first, or ship it unsized and measure after.
- Modules like this tend to **grow monotonically** with the project (one sweep
  grew with every correction shipped), so this one gets worse on its own if left.

---

## 7. Tests that exist but never run

**Measured: 172 modules; zero minutes saved.**

Where a directory is excluded wholesale and individual modules are re-added by
hand, anything nobody re-added never runs. Deleting them saves nothing — but
people believed those paths were covered, and one of them was cited in the
project's own conventions file as the thing enforcing a rule it had never
enforced. **The saving is honesty, not minutes.** Report it that way.

Find them by extracting the module list your CI actually names and diffing it
against what exists on disk.

---

## 8. Path filters

Not exercised in the original audit, so no measured figure — but it is the
obvious next lever once the above are done, and the reasoning is sound: a pull
request touching only documentation should not run an expensive application
suite.

```yaml
on:
  pull_request:
    paths-ignore:
      - 'docs/**'
      - '**.md'
```

**Traps:**

- ⚠️ **A filtered-out required check reports as *pending*, not passed**, and
  blocks the merge forever. The supported way to keep a required check green when
  it is filtered out is a second workflow of the same name whose job does nothing
  and succeeds. Test this on a throwaway pull request before relying on it.
- ⚠️ **Check what the "cheap" paths actually feed.** In a repo where documentation
  files are compiled into a served page, or where a gate reads a docs file, a
  docs-only change is not a no-op. Grep for consumers before excluding a path.

---

## 9. Jobs killed for memory

**Measured: a scanner killed at 6,969 MiB of a 7,938 MiB runner.**

A weekly job had been silently failing for ten days. The log said only "the runner
received a shutdown signal" — the out-of-memory kill leaves no message of its own.

**Diagnose** by logging memory from a background loop during the step:

```yaml
- name: Scan, with memory samples
  run: |
    ( while true; do
        echo "mem: $(free -m | awk '/Mem:/ {print $3" used, "$7" free"}')"
        sleep 10
      done ) &
    SAMPLER=$!
    trap "kill $SAMPLER 2>/dev/null" EXIT
    your-command-here
```

**Fix** with a runtime memory ceiling rather than the tool's own size limit. For
a Go tool, `GOMEMLIMIT: 4GiB` as step `env` made a job that was being killed
finish in 7 minutes.

**Traps:**

- ⚠️ **A per-file size limit may do nothing.** The scanner's `--max-target-megabytes`
  was measured not to help at all, because the check sits *after* the file is read,
  lowercased and decoded, with dozens of files in flight. **Read the tool's source
  to find where its limit is enforced** before trusting the flag.
- ⚠️ **Peak memory does not track the cap linearly.** Measured peaks at 5GiB /
  4GiB / 3GiB caps were 5,833 / 6,299 / 5,892 MiB — the 4GiB setting peaked
  *higher* than the 5GiB one. Lowering the cap buys time, not proportional
  headroom. Measure each setting; do not interpolate.
- A retry cannot fix an out-of-memory kill. If you add one, add an alert too, or
  the job just fails twice as expensively in silence.

---

## 10. Trials that were rejected on evidence

Include these in the write-up. A report containing only wins reads like advocacy.

| trial | result | why |
| --- | --- | --- |
| Parallelise the suite (`pytest-xdist`) | **no gain** | The runner has 2 cores. Worker startup and the duplicated session fixtures ate the parallelism. |
| Fail fast after N failures (`--maxfail`) | **~16 min/week, rejected** | Real, but cancelled by the cost of the re-run it forces — you learn about one failure, fix it, and pay for the whole suite again. |
| Per-file size cap on the secret scanner | **no effect** | See §9: the check runs after the read. |
| Delete superseded versioned directories | **zero minutes** | Scanners read git history; the bytes remain either way. Worth doing for clarity, not for spend. |

---

## 11. Standard levers this audit never exercised

Everything above carries a number measured in one real repo. **Nothing in this
section does** — these are the well-established levers that repo happened not to
need, collected here so a different repo is not missing them. Treat each as a
hypothesis to measure, and if you write one of them up, measure it first. Mixing
a figure lifted from a vendor page in with one you measured is how a cost report
stops being believed.

**a. Dependency installation with no cache.** Restoring a resolved dependency
tree is usually far cheaper than resolving it again. Key the cache on the
**lockfile hash**, never on the branch or a fixed string:

```yaml
- uses: actions/cache@v4
  with:
    path: ~/.cache/pip
    key: ${{ runner.os }}-pip-${{ hashFiles('**/requirements*.txt') }}
    restore-keys: ${{ runner.os }}-pip-
```

⚠️ A cache keyed on something that never changes serves a stale tree forever, and
the failure looks like a dependency bug rather than a cache bug. ⚠️ Restoring a
large cache is not free either — below roughly a minute of install time it can
cost more than it saves, so measure both arms rather than assuming.

**b. Jobs with no timeout.** This one is a tail risk rather than a daily cost,
which is why it gets missed: GitHub's default job timeout is **6 hours**, and a
hung job bills the whole way. One wedged network call can cost more than a week
of normal runs. Put a bound on every job at roughly twice its honest duration:

```yaml
jobs:
  test:
    timeout-minutes: 20
```

⚠️ Set it too tight and it fails legitimate slow runs; the 25% runner-speed
variance noted in Phase 1 is real, so leave headroom.

**c. The runner you are billed for.** Rates are multiples of standard Linux
2-core — Windows about 1.7×, macOS about **10×**, and larger runners scale with
core count. A macOS job that exists out of habit rather than because something
must be verified on macOS is the most expensive line in most bills.
⚠️ Dropping a platform is exactly the coverage cut the rule in SKILL.md is about:
keep at least one hosted run per platform you actually support, and cut
*frequency* (for example, macOS on the default branch and on release, not on
every pull request) rather than cutting the platform.

**d. Many tiny jobs.** This is the direct corollary of per-job rounding: eight
five-second jobs bill **eight minutes**; the same work in one job bills one.
Combining them is worth real money in a fan-out-heavy workflow.
⚠️ You lose parallelism and you lose per-job status granularity, so combining
jobs that are separately named in branch protection means changing required
checks — which needs the owner's approval.

**e. Matrix fan-out on every pull request.** A matrix multiplies job count, and
per-job rounding multiplies with it. The usual shape is a reduced matrix on pull
requests and the full one on the default branch or a schedule.
⚠️ Then a matrix cell only exercised nightly can break a pull request that looked
green, so this trades cost for a slower feedback loop rather than being free.

**f. Artifact and log retention.** Storage is billed separately from minutes and
does not show up in a minutes audit at all, so a repo that looks cheap on
compute can still be paying for months of test artefacts. Set
`retention-days` on `actions/upload-artifact` (the default is 90), and check the
repo-level default.
⚠️ Debugging an intermittent failure needs the artefacts from when it happened;
a 1-day retention makes a flaky test much harder to chase.

**g. Expensive gates running before cheap ones.** Ordering a fast lint or type
check ahead of a slow suite means an obviously broken push stops early instead of
paying for the whole pipeline. This saves nothing on a green run — it only pays
on failures, so its value is proportional to how often the suite goes red.

**h. Dependabot opening more pull requests than anyone merges.** Each one fires
the full pull-request pipeline. Weekly or grouped updates cost a fraction of
daily ones. ⚠️ Do not slow **security** updates to save minutes; group the
version bumps and leave the security ones alone.
