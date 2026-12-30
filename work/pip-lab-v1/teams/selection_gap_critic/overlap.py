"""Count concentration and cross-coverage without valuing any alternative."""
from collections import Counter, defaultdict
import json
from pathlib import Path
from runpy import run_path
from hashlib import sha256
import struct

here = Path(__file__).resolve().parent
ns = run_path(str(here/'check.py'))
require, source, planpin, receiptpin = (ns[k] for k in ('require','source','PROTOCOL','RECEIPT'))


def overlap():
    records = json.loads(source('run01/receipt.json', receiptpin))['records']
    info = json.loads(source('protocol.json', planpin))['data']
    output = {}
    for group in ('majors','solana'):
        pins = info['sources'][group]
        detail = json.loads(source('inputs/'+group+'.json',pins['json']))
        n, start = detail['hours'], detail['start']
        orig = source('inputs/'+group+'.bin',pins['bin'])
        missing = {sym:set() for sym in detail['symbols']}
        for k, (op, hi, lo, cl, q, count, tb) in enumerate(struct.iter_unpack('<7d',orig)):
            sym = detail['symbols'][k//n]
            if min(op,hi,lo,cl,q,count)<=0:
                missing[sym].add(start+3600*(k%n))
        avail = {}
        for line in source('inputs/'+group+'.jsonl',pins['jsonl']).splitlines():
            i, _, f = json.loads(line)
            avail[start+3600*i] = {sym for sym, row in zip(detail['symbols'],f) if row is not None}
        repeats, windows, counts = defaultdict(Counter), defaultdict(set), defaultdict(Counter)
        for rec in records:
            file = 'run01/arm-%02d.json' % rec['worker']
            paths = json.loads(source(file, rec['sha']))['books'][group]['outcomes']
            case, = [p for p in paths if p['scenario']=='standard' and p['phase']=='later']
            arm = 'resolved' if case['net'] is not None else 'prefix'
            for d,s,a,b,reason,*_ in case['trades']:
                peers = avail[d] - {s}
                complete = all(not any(a<=k<=b for k in missing[p]) for p in peers)
                endpoints = all(not ({a,b} & missing[p]) for p in peers)
                counts[arm]['closed']+=1
                counts[arm]['broad_complete']+=complete
                counts[arm]['broad_missing_endpoint']+=not endpoints
                counts[arm]['broad_complete_timed_sol_other']+=complete and reason=='time' and not s.startswith('SOLUS')
                counts[arm]['broad_endpoints_timed_sol_other']+=endpoints and reason=='time' and not s.startswith('SOLUS')
                repeats[arm][s,a,b]+=1
                windows[arm].add((a,b))
        for arm, c in counts.items():
            c['different_entry_exit_hours'] = len(windows[arm])
            c['different_asset_entry_exit_hours'] = len(repeats[arm])
            c['highest_multiplicity'] = max(repeats[arm].values())
            output[group+'/'+arm] = c
    return output


if __name__=='__main__':
    counts=overlap()
    check=(here/'Checks.json').read_bytes()
    summary=json.loads(check)['coverage']
    for label,c in counts.items():
        r = summary[label]
        require(c['closed']==r['closed'] and c['broad_complete']==r['broad_complete']
                and c['broad_missing_endpoint']==r.get('broad_endpoint_missing',0), 'counter mismatch')
    print(json.dumps({'check_sha':sha256(check).hexdigest(),'overlap':counts},sort_keys=True,indent=2))

