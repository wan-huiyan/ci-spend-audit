---
name: ci-spend-audit
description: Find where GitHub Actions minutes are actually going and cut them without losing test coverage. Use this whenever CI spend, Actions billing, runner minutes, a CI budget cap, or "why is CI so slow/expensive" comes up — including when someone says the repo is burning through the Actions budget, asks to speed up the test suite, asks which tests can be retired to save money, wants to know what CI costs per pull request, or is being asked by a manager to justify CI spend. Also use when a CI job is being killed, cancelled, or timing out and you need to find out what it is really doing. Reach for this even if the person frames it as a testing question rather than a cost question, because the money is usually not in the tests.
---

# Auditing and cutting GitHub Actions spend

## The finding that reframes the whole job

Everyone's first instinct — the person paying, the person who owns the repo, and
probably yours — is *"we are running too many tests."* In the audit this skill is
built from, all 88 test modules CI ran were checked against the thing each one
guards. **Zero were dead.** The 40 cheapest modules in the most expensive job cost
**46 seconds between them.** Deleting all forty would have saved under a minute a
run and removed forty real regression guards.

The money was somewhere else entirely: in **re-reading things that did not need
reading**, and in **runs that should never have started**. Those two categories
were a 62% cut to the cost of a push, with every assertion still intact.

So resist the pull toward coverage. Measure first, and let the measurement say
where to cut. If you arrive at "delete tests" you have probably skipped a step —
and it is the one change that trades money for risk, so it should be last, not
first.

## Phase 1 — Measure, because the intuition is wrong

**Billing is per JOB, rounded UP to the minute.** This is the single most
important mechanical fact and it changes what counts as expensive. A job that
runs three seconds bills a full minute. A workflow with 440 one-minute jobs costs
440 minutes. An aggregation job that exists only to collapse two checks into one
status is not free — it is a rounded minute on every run forever.

Run the bundled script rather than writing another one:

```bash
python3 scripts/billed_minutes.py --days 7
```

It reads per-job start and finish stamps from the Actions API, applies
`ceil(seconds / 60)` per job, and groups by **workflow × outcome**. That split
matters: it tells you whether you are paying for successes, for failures, or for
runs a newer push already superseded, and each one has a different fix.

### Measurement traps that produce confident wrong answers

These all happened during the real audit, several of them twice.

**A local measurement runs with credentials CI does not have.** A test module
ranked third-most-expensive at 92.8 seconds locally. In CI it is 16 seconds,
because locally it reached a real cloud API and rendered two large pages, and in
CI it gets an error page instead. Worse, the same investigation revealed the test
was *passing on a 500*. Two probes in a row concluded the wrong thing, and both
were true statements about a laptop and useless statements about CI. **Quote CI
totals from the run log; treat any per-module split measured locally as
indicative, and specifically distrust it for any module that talks to a network
service.**

**A saving measured on your machine does not carry to the runner.** A scan-scope
cut measured 43% locally and about 20% in CI. Quote minutes only from CI job logs,
comparing same-day runs.

**A window that straddles your own fix overstates the current rate.** Measuring
7 days the day after shipping a fix mixes pre- and post-fix days and reports a
rate that no longer exists. Measure a clean post-fix window separately and say
which is which. Conversely, a 3-day window over a weekend *understates* it — say
so rather than quoting the flattering number.

**Runner speed varies about 25% between identical runs.** A single before/after
pair is the right order of magnitude, not a ratio. Pair it with a multi-day mean.

## Phase 2 — Find the concentration before touching anything

Rank workflows by total billed minutes and look for the concentration. In the
real case two workflows were **89.3% of all spend**, which meant no change
outside those two could matter much — and that is worth knowing before you spend
a day optimising a workflow that is 1% of the bill.

Then go one level down inside the expensive job. Ask the test runner for
per-item timings (`pytest --durations=0`, or the equivalent) and aggregate to
whole modules, summing **every** phase — setup, call and teardown — because a
module whose cost is in a shared fixture looks free if you only sum the calls,
and it is fixed differently from one whose cost is in the test bodies.

What you are looking for is not "the slowest test". It is **a small number of
items holding most of the time**. In the audit, two modules were 80% of an
818-second step and the other forty were 46 seconds combined.

## What a saving is not allowed to cost

Two rules bound every fix below. They are the same shape as the fail-not-skip
trap: each one describes a change that *looks* like a saving on the billing page
while quietly removing a guarantee nobody re-checks.

**A cheaper workflow that no longer tests the merge candidate, a supported
platform, a release configuration, or a security boundary is not an
optimisation.** It is a coverage cut wearing a saving's clothes. If you cannot
name the assertion that still runs, you have not made the pipeline cheaper — you
have made it smaller. Say which of the four a change touches before you propose
it, and if it touches one, price it as a risk decision for whoever owns the
repo, not as a spend decision you can take yourself.

**Moving a job from automatic to manual or scheduled is a coverage cut unless it
has a named owner and a stated cadence.** "We can run it by hand when we need to"
is how a check stops running. The worked example from the real audit: a canary
deploy workflow was downgraded from mandatory to available-on-demand, and its
own decision record described it from then on as a diagnostic you could reach
for — and it had **zero runs, ever**. Nobody was lying;
there was simply no one whose job it was. Before you move anything off automatic,
write down who runs it and how often, and if you cannot fill both blanks, leave
it automatic or delete it honestly.

⚠️ **Changing a required status check or a branch-protection ruleset needs
explicit approval from whoever owns the repo, every time**, even when the change
is obviously right and even when it saves a lot. Those settings are the only
thing standing between an untested commit and the default branch, and someone
other than you chose them. Propose, do not adjust.

## Phase 3 — The fixes, in the order they actually paid

Full implementation detail, with the measured saving and the trap in each, is in
`references/fix-catalogue.md`. Read it when you get to implementing. The ranking:

1. **Scanning files that are excluded or irrelevant.** A secret scanner was
   reading a generated output directory that `.gitignore` had excluded a month
   earlier — **67% of everything it read**. Check what your scanners actually
   ingest before assuming the tool is just slow.
2. **Re-reading full history when only the diff matters.** The same scan re-read
   the entire repository history on every pull request. Scoped to the commits the
   pull request adds: **8 minutes to 59 seconds**, with the same detection on the
   range that matters.
3. **Runs a newer push already superseded.** A concurrency group with
   `cancel-in-progress` on pull-request workflows. In the week before it landed,
   **58% of pull-request minutes** were runs already overtaken. This is the
   single biggest lever in most active repos and costs nothing.
4. **The full suite on drafts.** Open pull requests as drafts and make the
   expensive job exit immediately with an explanatory note while the PR is a
   draft: **26 billed minutes down to 1** per push. ⚠️ It must *fail* rather than
   skip — GitHub reports a skipped job as **passed** to a required check, so a
   skipping guard lets untested code merge the moment the PR is marked ready.
5. **Rounded-minute jobs that produce nothing required.** An aggregation job
   billing ~330 minutes a week to produce a combined status that branch
   protection never referenced. Deleted.
6. **Repeated expensive setup inside one job.** Three steps re-extracted the same
   multi-megabyte artefact once per test. Hoisting the shared read into a
   session-scoped fixture took one step from 797s to 240s with every assertion
   intact. ⚠️ Size this one by instrumenting it, not by guessing — some tests
   legitimately need their own copy, and a promised number that does not arrive
   reads as a failed fix.
7. **Tests that exist but never run.** 172 modules that no CI step referenced.
   They gated nothing, so deleting them saved no minutes — but they were actively
   misleading, because people believed they were covered.

### What is *not* the lever

- **Retiring tests**, per the opening. Check before you believe a retirement:
  - A **version number in a job or directory name may name the pipeline, not
    the thing you think it versions.** A scoring job whose name carried an old
    version number was running daily in production, while the *model* it served
    was several versions ahead — the two version numbers were independent. A test
    naming the old number was testing production. Resolve what the number counts
    before retiring anything on the strength of it.
  - A **"superseded" page may still be linked and served.** Two pages labelled
    superseded in the interface were still registered routes, still rendered, and
    still reachable from the index. The label is a label, not a removal.
  - A **test named after a retired rule is often the guard that stops the rule
    coming back.** A sweep asserting that some withdrawn figure, claim or wording
    is absent exists *because* that thing was retired, and it is the only reason
    it stays retired. Deleting it un-retires it.
- **Deleting dead code directories.** Satisfying, and worth doing for clarity,
  but it saves **zero** CI minutes if your scanners read git history — the bytes
  are still in the history either way.

### Rejecting things on evidence is part of the work

Two plausible optimisations were trialled and **rejected on measurement**:
parallelising the test suite (no gain on a 2-core runner) and failing fast after
N failures (the saving was cancelled by the cost of the re-run it forces).
Writing those up, with numbers, is what makes the rest of the report credible to
the person paying. A report that only contains wins reads like advocacy.

## Phase 4 — Verify, then report to whoever is paying

Verify with **one green run before and one green run after, same suite**, using
the bundled script:

```bash
python3 scripts/run_cost.py BEFORE=<run_id> AFTER=<run_id>
```

Then give the person paying, in this order:

1. **The measured cost of one push, before and after.** This is the number they
   can hold in their head. Ours: 39 billed minutes → 15.
2. **Where the waste actually was**, named concretely. "The scanner was reading a
   directory git stopped tracking in August" lands; "we optimised CI" does not.
3. **What you rejected and why**, with the numbers.
4. **The dollar figure — from today's published rate, not from memory.** A
   standard Linux 2-core runner is **$0.006 per billed minute** as of 2026, so
   5,000 minutes a week is about **$30 a week, ~$130 a month**. ⚠️ **Confirm the
   rate before you send it.** GitHub cut every runner rate on 2026-01-01 (Linux
   2-core $0.008 → $0.006, Windows $0.016 → $0.010, macOS $0.080 → $0.062), which
   made every write-up carrying the old number 33% too expensive overnight —
   including one already sent to the person paying. The rate is a mutable fact,
   so carry the check, not the answer:
   `https://docs.github.com/en/billing/reference/actions-runner-pricing`.
   **Other runners are multiples of Linux**, and this is where a dollar estimate
   goes wrong by a factor rather than a percent: Windows is about 1.7× and macOS
   about **10×**, so a handful of macOS jobs can outweigh everything else in the
   repo. Check what your jobs run on before multiplying. Compute the figure —
   it is often far smaller than the anxiety around it, and on a plan with
   included minutes the real complaint may be that one repo is eating a shared
   org pool rather than the dollars. Both are fair; naming which one is in play
   makes the conversation concrete.
5. **A date you will re-measure and publish the real figure.** A projection
   invites argument; a committed re-measurement ends it.

⚠️ **Expect the person paying to be projecting from stale data.** Billing pages
lag, and a cap set from last week's rate will look like it expires in days when
the rate has already dropped tenfold. Re-measure a clean post-fix window and send
that, rather than arguing about the old number.

## Reading CI state without being fooled

A surprising share of this work is not being misled by the status icons.

- **A red check can be a note rather than a finding.** A draft-PR guard that
  fails in four seconds renders identically to a real failure. **Read the name of
  the failing step**, not the colour.
- **A cancelled job is red with no finding inside it.** Read its log before
  retrying. In the real case, "the runner received a shutdown signal" was a
  scanner being killed for running the runner out of memory — 7,137 MiB of 7,938
  — and no retry could ever have fixed it. Log memory during long steps
  (`free -m` in a background loop) so the next occurrence is diagnosable.
- **An out-of-memory kill may not be fixable with the tool's own size limit.**
  A per-file size cap did nothing because the check sat *after* the file was read
  and decoded, with dozens of files in flight. A runtime memory ceiling — for Go
  tools, `GOMEMLIMIT` — made the job finish. Read the tool's source to find where
  its limit is enforced before trusting the flag.
- **`gh pr checks` exits 0 when a check is red and when no CI ran at all.** Query
  the run list or the check rollup directly.
- **A skipped job reports as passed** to a required check. Anywhere you rely on a
  job to gate, confirm it fails rather than skips.
- **Push, wait for the push's run to appear, then mark ready.** Doing both in the
  same few seconds races: the push's run can be created after the ready run and
  still carry `draft: true`, cancelling the real run and leaving no run of the
  suite at all.

## Bundled resources

- `scripts/billed_minutes.py` — spend by workflow × outcome over a window, billed
  the way GitHub bills it. Start here, every time.
- `scripts/run_cost.py` — per-job billed minutes for named runs, and which step
  failed. Use it for before/after pairs and for "why did this PR cost so much".
- `references/fix-catalogue.md` — each fix from Phase 3 with the YAML or code, the
  measured saving, and the trap that makes it go wrong. Read before implementing.

### Where this skill stops

It is built from one deep single-repo audit, so it is strong on measuring a repo
honestly and weak on breadth. Two published skills cover what it does not, and
are worth reading rather than reinventing if your problem is shaped like theirs:

- **Auditing many repos at once, or an org-wide Actions bill** —
  `carlesandres/gha-cost-audit` sweeps repos and ranks them, and covers runner-OS
  multipliers and Dependabot scheduling as first-class levers.
- **Governance and review framing for a cost change** —
  `JeremyKuhne/thirtytwo` (`.agents/skills/github-actions-cost-optimization`),
  which is where the coverage rule above comes from.

Neither carries the measurement traps, the per-job rounding reframe, the
out-of-memory diagnosis or the rejected-trials table in this one, so the overlap
is smaller than the titles suggest.

## Leave receipts

Every figure in this method moves over time. Write the commands that produced
each number next to the number, in a probe directory or the workflow file itself,
so the next person re-derives rather than quoting you. A figure asserted from
memory is the same defect one level up — and in a cost audit, where the whole
argument rests on measurement, an unreproducible number is worth nothing.
