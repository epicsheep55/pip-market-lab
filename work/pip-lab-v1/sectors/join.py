"""Link the data custody, independent source audit and two independent scoring receipts."""
import csv,json,hashlib,sys
from pathlib import Path
from confirm import D,LAB,sha,read,META
T=LAB/'teams'
X=T/'extension_transfer'
SEAL='b4d6990b187dbd8d32ee034c0359a4a829ca148d4d07ad39780642aecb04c88c'
VERIFIED='f5feea7e2e5768d3fdd8dc44c61fb9aee40651bf93f767d6024de7cf51f514f3'
CHECK='ce9f4b435d52177be8e2bb0bc4efb089bb812829fdfe01101d97b6e232d84e09'
def score():
    assert sys.version_info[:2]==(3,12)and __debug__
    sources=read(D/'Prepared.json',META)
    op=read(D/'Operator.json',CHECK)
    assert op['method']==sha(D/'confirm.py')and op['prepared']==META
    s=read(X/'results/receipt.json',SEAL)['sealed']
    y=read(X/'review/receipt.json',VERIFIED)['details']
    assert s['code']==sources['code']==sha(X/'code.json') and y['lead']==SEAL
    assert y['adapter']==sha(X/'review/adapter.json')
    for g in ('upper','next'):
        assert s['inputs'][g+'.csv']['sha256']==sources['groups'][g]['sha256']==y['inputs'][g]==sha(D/(g+'.csv'))
        assert s['inputs'][g+'.csv']['rows']==op['groups'][g]['usable']
    assert set(s['output'])==set(y['ledgers'])and len(y['ledgers'])==8
    for k,h in y['ledgers'].items():
        p=X/'results'/k
        assert s['output'][k]['sha256']==h==sha(p)
        with p.open(encoding='ascii',newline='')as f:
            assert sum(1 for _ in csv.DictReader(f))==s['output'][k]['rows']==y['rows'][p.stem]
    reference=read(X/'readout.json','8be6b822fea8159ffb2924c16a8f2219fc71ebb7f5a94c3ecdb291a78bf424e0')['sealed']
    p=X/'review/summary.json'
    cmp=json.loads(p.read_bytes())['details']
    assert cmp['verified']==VERIFIED and cmp['matched']and cmp['readout']==sha(X/'readout.json')
    assert reference['source']==SEAL and not reference['interruptions']
    assert cmp['repeated_sales']=={'next':163,'upper':153}
    def table(name):
        with (X/'results'/(name+'.csv')).open(newline='')as f:return list(csv.DictReader(f))
    cases=table('cases')
    hold=table('passive')
    assert len(cases)==216 and len(hold)==48 and all(row['net']for row in cases+hold)
    decisions=table('comparisons')
    assert len(decisions)==6 and all(row['passes']=='False'and int(row['net'])<0 for row in decisions)
    primary={}
    for g in ('upper','next'):
        rows=[r for r in cases if r['window']=='full'and r['rule']=='renew'and r['scenario']=='standard'and r['group']==g]
        assert len(rows)==8 and all(int(r['net'])<0 for r in rows)
        one=next(r for r in rows if not r['omitted'])
        x={k:int(one[k])for k in ['sales','net','paid','received','raw','friction','extensions','cash','wins','stops','draw']}
        assert x['cash']-8000000==x['net']==x['received']-x['paid']==x['raw']-x['friction']
        primary[g]=x
    assert sum(y['cells'].values())==1526862
    return dict(scoring=SEAL,verification=VERIFIED,supplement=sha(p),prepared=META,operator=CHECK,full=primary,rows=y['rows'],matched_cells=sum(y['cells'].values()),method=sha(Path(__file__)))
def main(args):
    v=score()
    if args==['score']:
        print(v['full']);return
    mode,path,pin=args
    f=T/'sector_inputs'/path
    assert f.resolve()==f and f.is_relative_to(T/'sector_inputs')and f.suffix=='.json'
    q=read(f,pin)
    assert q['verdict']=='matched'and q['planned_slots']==490 and q['present_pairs_rehashed']==452 and q['absent_checksum_404s']==38
    assert q['slots_sha256']==sha(f.parent/'Slots.csv')and q['audit_sha256']==sha(f.parent/'audit.py')
    for name,h in q['release_sha256'].items():
        assert sha(D/name)==h
    v.update(source_audit=f.relative_to(LAB).as_posix(),source_check=pin)
    p=D/'Results.json'
    payload=(json.dumps(v,sort_keys=True,indent=2)+'\n').encode()
    if mode=='record'and not p.exists():
        with p.open('xb')as s:s.write(payload)
    assert p.read_bytes()==payload
    print('combined',sha(p))
if __name__=='__main__':main(sys.argv[1:])
