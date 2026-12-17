import json
import sys

sys.path.insert(0,'scripts/unknown_probes'); sys.path.insert(0,'.')
from features import features
from sample import load, pat_from_json

city, fn = sys.argv[1], sys.argv[2]
lay,_ = load(city)
rows=[]
for l in open(fn):
    r=json.loads(l); f=features(pat_from_json(r['pattern']), lay); f.update(status=r['status'], secs=r['secs'], branches=r['diag'].get('branches'))
    rows.append(f)
json.dump(rows, open(fn.replace('.jsonl','-feat.json'),'w'))
keys=['k','slack_all','slack_cons','cover_slack','cover_ratio','frontage','cap_slack','min_anchor_ratio','anchors_total']
for r in sorted(rows,key=lambda r:(r['status'],r['cover_slack'])):
    print(r['status'][:5], *[r[k] for k in keys], r['per_class'])
