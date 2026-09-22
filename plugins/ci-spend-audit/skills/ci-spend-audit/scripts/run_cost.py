#!/usr/bin/env python3
"""What specific Actions runs cost, per job, and which step turned one red.

Two jobs this does that a spend summary cannot:

  1. BEFORE/AFTER verification. Quote one green run on each side of a change,
     same suite, and print every job so the total can be checked rather than
     trusted. Runner speed varies about 25% between identical runs, so treat a
     single pair as the right order of magnitude and not as a ratio -- pair it
     with a multi-day mean from billed_minutes.py.

  2. "Why did this pull request cost so much?" Group every run triggered by the
     same push and see the shape. A red job that failed in four seconds is
     almost always an intentional guard (a draft-PR note), not a broken test --
     which is why this prints the name of the FAILING STEP. The colour of a
     check does not distinguish a finding from a note, and reading the step name
     is the habit that stops a guard being mistaken for a breakage.

Usage:
  python3 run_cost.py BEFORE=35020463644 AFTER=35267051427
  python3 run_cost.py "push 1=35595651274" "push 1=35595651400"
  python3 run_cost.py --repo owner/name TRIAL=123456

Labels may repeat: runs sharing a label are grouped and subtotalled, which is
how you price one push that fans out into several workflows.

Needs the `gh` CLI, authenticated.
"""
import argparse
import json
import math
import subprocess
import sys
from collections import OrderedDict
from datetime import datetime

# Standard Linux 2-core. GitHub cut every runner rate on 2026-01-01, so confirm
# this before quoting a dollar figure to anyone:
#   https://docs.github.com/en/billing/reference/actions-runner-pricing
LINUX_2CORE_RATE = 0.006


def gh_json(args, timeout=120):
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
    ap.add_argument("pairs", nargs="+", metavar="LABEL=RUN_ID")
    ap.add_argument("--repo", help="owner/name (default: the current repo)")
    args = ap.parse_args()

    repo = args.repo or current_repo()

    groups = OrderedDict()
    for item in args.pairs:
        if "=" not in item:
            raise SystemExit(f"Expected LABEL=RUN_ID, got {item!r}")
        label, rid = item.split("=", 1)
        groups.setdefault(label.strip(), []).append(rid.strip())

    grand = 0
    for label, run_ids in groups.items():
        subtotal = 0
        print(f"\n{label}")
        for rid in run_ids:
            jobs = gh_json(["api", f"repos/{repo}/actions/runs/{rid}/jobs?per_page=100",
                            "--jq", ".jobs"])
            for j in jobs:
                concl = j.get("conclusion") or "running"
                if not j.get("completed_at") or concl == "skipped":
                    print(f"    0 min  ({concl:9s})        {j['name']}")
                    continue
                secs = (iso(j["completed_at"]) - iso(j["started_at"])).total_seconds()
                mins = max(1, math.ceil(secs / 60))
                subtotal += mins
                # The failing STEP is the thing that separates a real breakage
                # from a deliberate early exit. Always surface it.
                failed = [s["name"] for s in j.get("steps", [])
                          if s.get("conclusion") == "failure"]
                note = f"   <- failing step: {failed[0]}" if failed else ""
                print(f"    {mins:>2} min  ({concl:9s}) {secs:5.0f}s  {j['name']}{note}")
        print(f"    {'-' * 46}\n    {subtotal} billed minutes")
        grand += subtotal

    if len(groups) > 1:
        print(f"\nGRAND TOTAL: {grand} billed minutes   "
              f"(${grand * LINUX_2CORE_RATE:.2f} at ${LINUX_2CORE_RATE}/min,\n"
              f"             standard Linux 2-core; Windows ~1.7x, macOS ~10x)")


if __name__ == "__main__":
    sys.exit(main())
