#!/usr/bin/env python3
"""Summarise the bridge's run log (~/neural-core/runs.jsonl): latency, ack path, turns, cost.

    python3 runs_report.py [runs.jsonl] [--since YYYY-MM-DD]

Costs are Claude Code's estimate at API list price: an estimate of the bill with an API key,
and on a subscription only a proxy for quota use, not a bill. In the log, cost_usd is the
running total of the session; this prints the per-request and monthly figures.

Needs neural_bridge.py next to it (as on jarvis-node) or in ../addon/neural_core (the repo).
"""
import statistics
import sys
from collections import defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[1:1] = [str(HERE), str(HERE.parent / "addon/neural_core")]
from neural_bridge import month_spend, read_runs, request_costs  # noqa: E402


def pct(xs, p):
    xs = sorted(xs)
    return xs[min(len(xs) - 1, int(round(p / 100 * (len(xs) - 1))))] if xs else None


def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    since = sys.argv[sys.argv.index("--since") + 1] if "--since" in sys.argv else ""
    path = Path(args[0] if args and args[0] != since else Path.home() / "neural-core/runs.jsonl")
    every = read_runs(path)
    # Costs come from the whole log: --since must not cut off a session's earlier total.
    cost_of = {id(r): c for r, c in zip(every, request_costs(every))}
    runs = [r for r in every if r["ts"][:10] >= since]
    if not runs:
        print("no runs")
        return
    ok = [r for r in runs if not r.get("is_error")]
    direct = [r for r in ok if not r.get("deferred")]
    deferred = [r for r in ok if r.get("deferred")]
    print(f"{path}  {runs[0]['ts'][:16]} .. {runs[-1]['ts'][:16]}  ({len(runs)} requests)")
    print(f"errors: {len(runs) - len(ok)}  " + ", ".join(sorted({str(r.get('error')) for r in runs if r.get('is_error')})))
    print(f"direct (answered inside the ack deadline): {len(direct)}   deferred (\"On it.\" + announce): {len(deferred)}")
    for name, rs in (("direct", direct), ("deferred", deferred)):
        a = [r["answer_s"] for r in rs]
        if a:
            print(f"  {name:8s} answer_s p50 {statistics.median(a):.1f}  p90 {pct(a, 90):.1f}  max {max(a):.1f}")
    by_turns = defaultdict(list)
    for r in ok:
        by_turns[r.get("turns")].append(r["answer_s"])
    print("by turns: " + "  ".join(f"{t} turn(s): n={len(v)} p50 {statistics.median(v):.1f}s"
                                   for t, v in sorted(by_turns.items(), key=lambda kv: kv[0] or 0)))
    per_day = defaultdict(lambda: [0, 0.0])
    for r in runs:
        d = per_day[r["ts"][:10]]
        d[0] += 1
        d[1] += cost_of[id(r)]
    print("per day (requests, API-equivalent $):")
    for day, (n, c) in sorted(per_day.items()):
        print(f"  {day}  {n:3d}  ${c:.2f}")
    claude = [cost_of[id(r)] for r in runs if not r.get("local")]
    if claude:
        print(f"total API-equivalent: ${sum(claude):.2f}, mean ${statistics.mean(claude):.3f}/Claude request")
    print("per month (Claude requests, API-equivalent $; whole log, notional on a subscription):")
    for month in sorted({r["ts"][:7] for r in runs}):
        usd, n = month_spend(every, month)
        print(f"  {month}  {n:4d}  ${usd:.2f}")
    slow = sorted(ok, key=lambda r: -r["answer_s"])[:5]
    print("slowest:")
    for r in slow:
        print(f"  {r['answer_s']:5.1f}s {r.get('turns')}t  {r['text'][:60]!r}")


if __name__ == "__main__":
    main()
