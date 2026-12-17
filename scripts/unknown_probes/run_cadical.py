import json
import multiprocessing as mp
import sys
import time

sys.path.insert(0,'scripts/unknown_probes'); sys.path.insert(0,'.')
import sample
from sat_probe import sat_probe

city, src, out, limit = sys.argv[1], sys.argv[2], sys.argv[3], float(sys.argv[4])
statuses = set(sys.argv[5].split(',')) if len(sys.argv) > 5 else {'UNKNOWN'}
def job(r):
    lay = sample._CITY['lay']; d={}
    t=time.monotonic()
    st = sat_probe(sample.pat_from_json(r['pattern']), set(lay.region.cells), lay.road_needing(), limit, diag=d)
    return {'k':r['k'],'idx':r['idx'],'orig':r['status'],'status':st,'secs':round(time.monotonic()-t,2),'diag':{k:v for k,v in d.items() if k!='stats'}}
rows=[json.loads(l) for l in open(src)]
rows=[r for r in rows if r['status'] in statuses]
with mp.get_context('fork').Pool(4, initializer=sample._init, initargs=(city,)) as p, open(out,'w') as fh:
    for r in p.imap_unordered(job, rows):
        fh.write(json.dumps(r)+'\n'); fh.flush(); print(r['k'],r['idx'],r['orig'],'->',r['status'],r['secs'],r['diag'].get('build_s'),flush=True)
