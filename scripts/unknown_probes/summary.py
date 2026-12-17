"""One line per collect run: best, events, probe status counts and seconds."""
import collections
import json
import pathlib
import sys

for d in sys.argv[1:]:
    d = pathlib.Path(d)
    run = json.loads((d / "run.json").read_text())
    c, s = collections.Counter(), collections.Counter()
    for line in (d / "instances.jsonl").read_text().splitlines():
        r = json.loads(line)
        c[r["status"]] += 1
        s[r["status"]] += r["secs"]
    print(d.name, "best", run["best"], "events", run["events"],
          "probes", dict(c), "secs", {k: round(v) for k, v in s.items()})
