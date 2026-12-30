"""Read a released, bounded public study prefix offline. Never queries an endpoint."""
from pathlib import Path
import csv,json,sys,math
from datetime import datetime,timezone
from rebuild import ARMS,TEAMS,cut,demand,digest,local,seal,unpack,inspect_slot
from aggregate import summarize,compare_stats

HOME=Path(__file__).resolve().parent
SOURCE=HOME.parents[1]/'architecture'/'comparison'
def rebuild(n,packet_loader,sealid):
    demand(type(n)==int and 1<=n<=60,'prefix length')
    rows=[]
    legs=[]
    trace=[]
    proofs=[]
    for i in range(n):
        def get(phase):
            content=packet_loader(i,phase)
            record=unpack(content)
            proofs.append(dict(slot=i,stage=phase,sha256=digest(content),state=record['state']))
            return record
        picks,coverage,arms=inspect_slot(i,get('before'),lambda:get('later'),sealid)
        rows.extend(picks)
        trace.extend(coverage)
        legs.extend(arms)
    assert len(proofs)==2*n and len(trace)==n*9
    for r in rows:r['cutoff']=datetime.fromtimestamp(cut(r['slot']),timezone.utc).strftime('%Y-%m-%d %H:%M:%S')
    summaries=summarize(rows,n)
    summaries.update(received=sum(x['state']=='ready' for x in proofs),public_rows=len(legs),seal=sealid)
    return dict(summary=summaries,legs=legs,pairs=rows,status=trace,files=proofs)
def csvcheck(rows,serialized):
    key=lambda r:(int(r['slot']),r['category'],r['comparison'])
    current={key(r):r for r in rows}
    source=list(csv.DictReader(serialized.splitlines()))
    expected={key(r):r for r in source}
    demand(len(current)==len(rows) and len(expected)==len(source),'duplicate matched rows')
    issues=[]
    required=set('slot cutoff category comparison asset yes quote at volume ask bid minimum entry_gate resale_gate later_at later_bid peers count self_draw net gross drift stress focal_net reference_net status absent_peers'.split())
    for k in sorted(set(current)|set(expected)):
        if k not in current or k not in expected:
            issues.append((k,'missing row'))
            continue
        found,claimed=current[k],expected[k]
        demand(set(claimed)==required,'schema differs from frozen export')
        for f in sorted(required):
            a,b=found[f],claimed[f]
            if a is None:ok=b==''
            elif type(a) in (int,float):
                try:
                    tolerance=1e-10 if f in ('net','gross','drift','stress','focal_net','reference_net') else 0
                    parsed=float(b)
                    ok=math.isfinite(parsed) and abs(a-parsed)<=tolerance
                except (TypeError,ValueError):ok=False
            else:ok=str(a)==b
            if not ok:issues.append((k,f))
    return issues

def release(n,compare_final=False):
    demand(type(n)==int and 1<=n<=60 and (not compare_final or n==60),'released prefix only')
    lock=seal(SOURCE)
    def fetch(i,kind):
        demand(0<=i<n and kind in ('before','later'),'unreleased slot')
        return local(SOURCE/'observations'/f'{i:02d}-{kind}.json.gz')
    document=rebuild(n,fetch,lock)
    if compare_final:
        final=SOURCE/'final'
        report=json.loads(local(final/'Results.json'))
        linked=local(final/'Matched.csv').decode('utf-8-sig')
        document['summary_conflicts']=compare_stats(document['summary'],report)
        document['pair_conflicts']=csvcheck(document['pairs'],linked)
    dest=HOME/(f'prefix-{n:02d}'+('-final' if compare_final else '')+'.json')
    blob=json.dumps(document,allow_nan=False,sort_keys=True,separators=(',',':')).encode()
    if dest.exists():demand(dest.read_bytes()==blob,'retained prefix changed')
    else:
        with dest.open('xb') as fp:fp.write(blob)
    return {'n':n,'sha256':digest(blob),'pairs':len(document['pairs']),
            'summary_mismatches':len(document['summary_conflicts']) if compare_final else None,
            'pair_mismatches':len(document['pair_conflicts']) if compare_final else None}
if __name__=='__main__':
    import argparse
    p=argparse.ArgumentParser(description='Only after explicit milestone release. No observation calls, no polling.')
    p.add_argument('--released-prefix',type=int,required=True)
    p.add_argument('--compare-final',action='store_true')
    args=p.parse_args()
    print(release(args.released_prefix,args.compare_final))
