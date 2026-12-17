"""Compare a re-solve file against the original sample (status and time)."""
import collections
import json
import sys

orig = {(r["k"], r["idx"]): r for r in map(json.loads, open(sys.argv[1]))}
new = [json.loads(x) for x in open(sys.argv[2])]
tab = collections.Counter()
t_old = t_new = 0.0
bad = []
for r in new:
    o = orig[(r["k"], r["idx"])]
    tab[(o["status"], r["status"])] += 1
    t_old += o["secs"]
    t_new += r["secs"]
    if {o["status"], r["status"]} == {"SAT", "UNSAT"}:
        bad.append((r["k"], r["idx"], o["status"], r["status"]))
print("old -> new:", dict(sorted(tab.items())))
print(f"probe seconds: old {t_old:.1f}  new {t_new:.1f}  n={len(new)}")
slow = sorted(r["secs"] for r in new)
print("new secs p50/p90/max:", slow[len(slow) // 2], slow[int(len(slow) * .9)], slow[-1])
print("CONTRADICTIONS:", bad)
