"""PIP-355. A single local, bounded read of the disarmed public decision projection."""
from pathlib import Path
from datetime import datetime,timezone
from collections import Counter
from decimal import Decimal as D
from hashlib import sha256
import time,json,sys
F=Path(__file__).resolve().parent
OPS=F.parents[1]
START=int(datetime(2026,12,29,23,23,tzinfo=timezone.utc).timestamp())
END=START+1800
def sha(p):
    assert p.resolve()==p and p.is_file()
    return sha256(p.read_bytes()).hexdigest()
EXPECTED=["e0cd485d42c75b655bf72c30e2006ebbd6f2eded549a37590df4d537a835cd76","83678b83912e265007c3c1f578a0df2c2fe1aaacc689190435bee31bb532f1b0","4220f3c7adf18fd59603d480eb9e21393ff790ff392779201bd6f7ee69610dae","1749f3146be7d8848585b4883f114445805f12cb04b523626f13668428bc900c"]
def seals():
    a=[sha(F/'Plan.md'),sha(F.parent/'sample/first.py'),sha(F.parent/'diagnosis/observe.py'),sha(F.parent/'impact/record.py')]
    assert a==EXPECTED
    return a
seals()
sys.path.insert(0,str(F.parent/'impact'))
import record
sys.path.pop(0)
assert Path(record.__file__).resolve()==F.parent/'impact/record.py'
d,f=record.d,record.f
assert d.inputs()==d.PINS
f.A,f.B=START,END
def save(name,obj):
    dest=F/name
    assert dest.resolve()==dest and dest.parent==F
    raw=(json.dumps(obj,indent=2,sort_keys=True,allow_nan=False)+'\n').encode()
    with dest.open('xb')as t:t.write(raw)
    return sha(dest)
def review(rows):
    def pre(x):return d.verified(x)and x['migration']and x['rug']
    def approved(x):return pre(x)and x['macro']and not x['veto']
    def calc(x):
        p=x['principal'];fee=x['fee'];back=x['back']
        assert x['quote']and p==x['amount']and type(back)is int and back>0
        zero=(p*95+99)//100
        assert x['threshold']==zero+fee*2 and x['ceiling']==(20*back-19*p)//40
        return dict(i=x['i'],principal=p,fee=fee,back=back,charged=zero+2*fee,zero=zero,
                    pass_charged=20*(back-2*fee)>=19*p,pass_zero=20*back>=19*p)
    def group(a):
        priced=[calc(r)for r in a if r['quote']]
        return dict(rows=len(a),pools=len({(r['asset'],r['pool'])for r in a}),
                    repeats=len(a)-len({(r['asset'],r['pool'],r['principal'])for r in a}),
                    markets_verified=sum(d.verified(r)for r in a),
                    usable=len(priced),blocked_by_fee=sum(not r['pass_charged']for r in priced),
                    passed_with_fee=sum(r['pass_charged']for r in priced),
                    passed_zero_fee=sum(r['pass_zero']for r in priced),
                    changed=sum(r['pass_zero']and not r['pass_charged']for r in priced),
                    approved=sum(approved(r)for r in a),reasons=dict(Counter(r['quote_reason']for r in a)))
    assert rows and all(x['i']==j and START<=x['at']<END and x['asset']!=x['pool'] and
                         type(x['principal'])is int and x['principal']>0 and x['veto']==(not(x['rug']and x['macro']))
                         for j,x in enumerate(rows))
    assert all(a['cycle']<=b['cycle'] and a['at']<=b['at']for a,b in zip(rows,rows[1:]))
    assert len(set((x['cycle'],x['asset'])for x in rows))==len(rows)
    left=rows[0]['at']-START
    right=END-rows[-1]['at']
    gap=max((y['at']-x['at']for x,y in zip(rows,rows[1:])),default=0)
    assert 0<=left<=90 and 0<right<=90 and 0<=gap<=120
    subset=[r for r in rows if pre(r)]
    qualifying=[r['i']for r in rows if approved(r)]
    idx=qualifying[0]if qualifying else None
    return dict(coverage=dict(ok=True,start_gap_s=left,end_gap_s=right,max_gap_s=gap),
                all=group(rows),guard=group(subset),guard50=group([r for r in subset if r['principal']==500000]),
                sizes={str(n):group([r for r in subset if r['principal']==n])for n in sorted({r['principal']for r in subset})},
                first=idx,first_50=idx is not None and rows[idx]['principal']==500000,
                first_usable=idx is not None and rows[idx]['quote'],
                qualified=qualifying,comparisons=[calc(x)for x in rows if x['quote']],verified_trades=0,live_authority=False)
def project(logs):
    rows,source=f.project(logs)
    for log,r in zip(logs,rows,strict=True):
        d.annotate(log,r)
        c=log['evidence']
        r.update(record.impact(c.get('quote_status')))
        r['base']={f.m.NATIVE:'SOL',f.m.STABLE:'USDC'}.get(c.get('quote_mint'),'other')
    out=review(rows)
    assert out['qualified']==source['qualifying'] and out['first']==source['selected']
    assert source['eligible_at_review']==out['all']['markets_verified'] and source['observations']==len(rows)
    return rows,out
def collect(pin):
    t=time.time()
    assert END+30<=t<END+600 and sha(Path(__file__).resolve())==pin
    assert not any((F/name).exists()for name in ['Attempt.json','Rows.json','Missing.json','Counts.json'])
    start=save('Attempt.json',dict(when=t,program=pin,pins=seals(),underlying=d.inputs(),start=START,end=END))
    try:
        f.disarmed()
        logs=f.public_lines()
        rows,out=project(logs)
        f.disarmed()
        assert seals()==EXPECTED and d.inputs()==d.PINS and sha(Path(__file__).resolve())==pin
        assert time.time()>=t
    except Exception as exc:
        status=save('Missing.json',dict(stage='read_or_coverage',kind=type(exc).__name__,missing=True,
                                         attempt=start,verified_trades=0,live_authority=False))
        print('unavailable',type(exc).__name__,status)
        return
    r=save('Rows.json',rows)
    if out['first']is not None:
        chosen=rows[out['first']]
        age=[str(D(str(t))-D(str(chosen[k])))for k in ('at','migration_at')]
    else:age=None
    tag=save('Counts.json',dict(rows=r,attempt=start,disarmed_before=True,disarmed_after=True,public_only=True,
        first_age_on_read_seconds=age,study=out,automatic_credit=False))
    print(tag, 'sample',len(rows),'usable',out['all']['usable'],'both',len(out['qualified']),'first',out['first'])
if __name__=='__main__':
    assert sys.flags.isolated and sys.flags.no_site and sys.flags.dont_write_bytecode and __debug__ and sys.version_info[:2]==(3,12)
    if sys.argv[1:]==['prepare']:print(START,END,sha(Path(__file__).resolve()))
    elif len(sys.argv)==3 and sys.argv[1]=='observe':collect(sys.argv[2])
    else:raise SystemExit('Invalid mode')
