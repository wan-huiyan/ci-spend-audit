#!/usr/bin/env python3
"""GitHub Actions spend, measured the way GitHub actually bills it.

Billing is per JOB, rounded UP to the minute. A three-second job bills a full
minute, so a workflow made of many tiny jobs can cost far more than its wall
clock suggests. Summing run durations instead of per-job ceilings understates a
busy repo badly, which is why this script exists rather than a one-liner.

It groups by workflow x outcome because each outcome needs a different fix:
  success    -> the run did its job; make the job itself cheaper
  failure    -> paying to discover the same breakage repeatedly
  cancelled  -> a newer push superseded it; it still bills for what it ran
  skipped    -> free, and worth confirming it really is skipping

Usage:
  python3 billed_minutes.py                      # last 7 days, current repo
  python3 billed_minutes.py --days 3             # a clean post-fix window
  python3 billed_minutes.py --repo owner/name
  python3 billed_minutes.py --days 14 --json out.json
  python3 billed_minutes.py --workflow pytest.yml # one workflow only

Needs the `gh` CLI, authenticated.

CAVEAT worth repeating in whatever you write up: a window that straddles a fix
you shipped mixes two different rates and reports one that no longer exists.
A short window over a weekend understates a working week. Say which you used.
"""
import argparse
import json
import math
import subprocess
import sys
from collections import defaultdict
from datetime import datetime, timedelta, timezone

# Standard Linux 2-core, GitHub's published rate. VERIFY IT before quoting a
# dollar figure to anyone: GitHub cut every runner rate on 2026-01-01 (Linux
# 2-core $0.008 -> $0.006, Windows $0.016 -> $0.010, macOS $0.080 -> $0.062),
# which silently made every older write-up 33% too expensive.
#   https://docs.github.com/en/billing/reference/actions-runner-pricing
# Other runners are multiples of this one, so a repo with Windows or macOS jobs
# needs --rate rather than the default:
#   Windows 2-core ~1.7x Linux     macOS 3/4-core ~10x Linux
# Larger runners scale with core count and are charged even where the plan's
# included minutes would otherwise cover a standard runner.
LINUX_2CORE_RATE = 0.006


def gh_json(args, timeout=180):
    out = subprocess.run(["gh"] + args, capture_output=True, text=True, timeout=timeout)
    if out.returncode != 0:
        raise SystemExit(f"gh failed: {out.stderr[:400]}")
    return json.loads(out.stdout)


def current_repo():
    # Note: `gh --jq .field` prints a BARE string, which is not valid JSON, so
    # this asks for the object and picks the field out here.
    out = subprocess.run(["gh", "repo", "view", "--json", "nameWithOwner"],
                         capture_output=True, text=True, timeout=30)
    if out.returncode != 0:
        raise SystemExit("Could not detect the repo (are you inside one, and is "
                         f"`gh` authenticated?). Pass --repo owner/name.\n{out.stderr[:300]}")
    return json.loads(out.stdout)["nameWithOwner"]


def iso(ts):
    return datetime.fromisoformat(ts.replace("Z", "+00:00"))


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--days", type=int, default=7, help="window size (default 7)")
    ap.add_argument("--repo", help="owner/name (default: the current repo)")
    ap.add_argument("--workflow", help="restrict to one workflow file, e.g. pytest.yml")
    ap.add_argument("--json", dest="json_out", help="write the per-run rows here")
    ap.add_argument("--max-pages", type=int, default=20,
                    help="safety stop when paging the runs list (default 20)")
    ap.add_argument("--rate", type=float, default=LINUX_2CORE_RATE,
                    help=f"$ per billed minute (default {LINUX_2CORE_RATE}, standard "
                         "Linux 2-core; Windows ~1.7x, macOS ~10x)")
    args = ap.parse_args()

    repo = args.repo or current_repo()
    since = datetime.now(timezone.utc) - timedelta(days=args.days)

    base = f"repos/{repo}/actions"
    listing = (f"{base}/workflows/{args.workflow}/runs" if args.workflow
               else f"{base}/runs")

    runs, page = [], 1
    while page <= args.max_pages:
        batch = gh_json(["api", f"{listing}?per_page=100&page={page}",
                         "--jq", ".workflow_runs"])
        if not batch:
            break
        runs.extend(batch)
        if min(iso(r["created_at"]) for r in batch) < since:
            break
        page += 1

    runs = [r for r in runs if iso(r["created_at"]) >= since]
    if not runs:
        raise SystemExit(f"No runs in the last {args.days} days for {repo}.")
    print(f"{repo}: {len(runs)} runs created in the last {args.days} days")

    rows = []
    for i, r in enumerate(runs):
        if i and i % 25 == 0:
            print(f"  fetching jobs {i}/{len(runs)}...", flush=True)
        try:
            jobs = gh_json(["api", f"{base}/runs/{r['id']}/jobs?per_page=100",
                            "--jq", ".jobs"])
        except SystemExit:
            continue  # a job listing can 404 once a run is expired; skip it
        billed = seconds = 0
        for j in jobs:
            if not j.get("started_at") or not j.get("completed_at"):
                continue
            s = (iso(j["completed_at"]) - iso(j["started_at"])).total_seconds()
            if s < 0:
                continue  # clock skew on the runner; do not let it subtract
            seconds += s
            billed += max(1, math.ceil(s / 60))  # the rounding-up that matters
        rows.append({
            "id": r["id"], "workflow": r["name"], "event": r["event"],
            "conclusion": r["conclusion"], "created_at": r["created_at"],
            "billed_min": billed, "job_seconds": round(seconds), "n_jobs": len(jobs),
        })

    if args.json_out:
        with open(args.json_out, "w") as fh:
            json.dump(rows, fh, indent=2)
        print(f"  per-run rows written to {args.json_out}")

    agg = defaultdict(lambda: {"n": 0, "billed": 0})
    for r in rows:
        a = agg[(r["workflow"], r["conclusion"] or "in_progress")]
        a["n"] += 1
        a["billed"] += r["billed_min"]

    print(f"\n{'workflow':<38} {'outcome':<12} {'runs':>5} {'billed':>8} {'per run':>8}")
    for (w, c), a in sorted(agg.items(), key=lambda x: -x[1]["billed"]):
        print(f"{w[:37]:<38} {c:<12} {a['n']:>5} {a['billed']:>8} {a['billed']/a['n']:>8.1f}")

    total = sum(a["billed"] for a in agg.values())
    weekly = total / args.days * 7
    print(f"\nTOTAL billed minutes in window: {total}   ({weekly:.0f}/week at this rate)")
    print(f"At ${args.rate}/min: ${weekly * args.rate:.2f}/week, "
          f"${weekly * args.rate * 52 / 12:.0f}/month")
    if args.rate == LINUX_2CORE_RATE:
        print("  (standard Linux 2-core. Windows jobs cost about 1.7x that and "
              "macOS about 10x,\n   so re-run with --rate if this repo is not all "
              "Linux. Confirm the rate at\n   "
              "https://docs.github.com/en/billing/reference/actions-runner-pricing"
              "\n   -- every rate moved on 2026-01-01.)")
    if args.days < 5:
        print("\n  NOTE: a window under 5 days may sit on a weekend and understate "
              "a working week.\n  Say which window you used when you quote this.")


if __name__ == "__main__":
    sys.exit(main())
