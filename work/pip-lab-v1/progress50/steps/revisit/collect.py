"""PIP-387. A new one-time local read of the disarmed public decision projection."""
from pathlib import Path
from datetime import datetime,timezone
from collections import Counter
from decimal import Decimal as D
from hashlib import sha256
import time,json,sys
F=Path(__file__).resolve().parent
OPS=F.parents[1]
START=int(datetime(2026,12,30,0,10,tzinfo=timezone.utc).timestamp())
END=START+900
def sha(p):
    assert p.resolve()==p and p.is_file()
    return sha256(p.read_bytes()).hexdigest()
EXPECTED=["1e83a754d0cb7b93008c0fd8a23ff1cac76dfbc8af3eda3a907051eabade7953","83678b83912e265007c3c1f578a0df2c2fe1aaacc689190435bee31bb532f1b0","4220f3c7adf18fd59603d480eb9e21393ff790ff392779201bd6f7ee69610dae","1749f3146be7d8848585b4883f114445805f12cb04b523626f13668428bc900c"]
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
def simulation(rows):
    assert rows
    def key(x):return x['asset'],x['pool'],x['principal']
    def early(x):return d.verified(x)and x['migration']and x['rug']
    def ripe(x):return early(x)and x['macro']and not x['veto']
    unlock={}
    kept=[]
    hidden=[]
    why=[]
    first,prices={},{}
    for idx,x in enumerate(rows):
        assert idx==x['i']
        market=key(x)
        stamp=D(str(x['at']))
        if early(x):first.setdefault(market,idx)
        if x['quote']:prices.setdefault((*market,x['back']),idx)
        due=unlock.get(market)
        if due is not None and stamp<due[0]:
            y=rows[due[1]]
            assert key(y)==market and y['veto']and 0<=stamp-D(str(y['at']))<120
            fields=('confirmed','covered','dex','same_mint','same_pool','source','migration','rug',
                    'macro','veto','quote','quote_reason','macro_reason','inferred','base','impact_kind',
                    'side','route_also','exit_skipped','band','fee','back')
            changed=[k for k in fields if x[k]!=y[k]]
            if d.verified(y)!=d.verified(x):changed.append('verified_market')
            hidden.append(idx)
            why.append(dict(i=idx,previous=y['i'],elapsed=str(stamp-D(str(y['at']))),different=changed))
        else:
            kept.append(idx)
            if x['veto']:unlock[market]=(stamp+D(120),idx)
            else:unlock.pop(market,None)
    assert sorted(kept+hidden)==list(range(len(rows)))
    def describe(indices):
        a=[rows[j]for j in indices]
        return dict(rows=len(a),pools=len({key(x)[:2]for x in a}),unique_sizes=len({key(x)for x in a}),
                   verified=sum(d.verified(x)for x in a),preliminary=sum(early(x)for x in a),
                   usable=sum(x['quote']for x in a),preliminary_usable=sum(early(x)and x['quote']for x in a),
                   usable50=sum(x['quote']and x['principal']==500000 for x in a),
                   risk=sum(ripe(x)for x in a),first_preliminary=sum(i in first.values()for i in indices),
                   first_price=sum(i in prices.values()for i in indices),
                   sizes=dict(Counter(str(x['principal'])for x in a)))
    total=describe(range(len(rows)))
    left=describe(kept);lost=describe(hidden)
    for k in total:
        if k not in ('pools','unique_sizes','sizes'):assert total[k]==left[k]+lost[k]
    prior=set()
    firsts={}
    for x in rows:
        firsts.setdefault(key(x)[:2],x['i'])
        if x['quote']:prior.add((key(x)[:2],x['i']))
    miss=sum(firsts[pair]!=i for pair,i in prior)
    reject=not hidden or any(lost[k]for k in ('first_preliminary','usable','first_price','risk'))
    return {'all':total,'retained':left,'hidden':lost,'retained_indices':kept,'hidden_indices':hidden,
            'comparisons':why,'changed_hidden':sum(bool(x['different'])for x in why),
            'would_drop_usable_if_one_per_pool':miss,'reject_delay':reject,
            'changed_live_rule':False,'new_sales':0,'approval_granted':False}
def collect(pin):
    t=time.time()
    assert END+30<=t<END+600 and sha(Path(__file__).resolve())==pin
    assert not any((F/name).exists()for name in ['Attempt.json','Rows.json','Missing.json','Counts.json'])
    start=save('Attempt.json',dict(when=t,program=pin,pins=seals(),underlying=d.inputs(),start=START,end=END))
    try:
        f.disarmed()
        logs=f.public_lines()
        rows,out=project(logs)
        revisit=simulation(rows)
        assert revisit['all']['risk']==len(out['qualified']) and revisit['all']['rows']==out['all']['rows']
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
        first_age_on_read_seconds=age,study=out,diagnostic=revisit,automatic_credit=False))
    print(tag, 'sample',len(rows),'usable',out['all']['usable'],'both',len(out['qualified']),'first',out['first'])
if __name__=='__main__':
    assert sys.flags.isolated and sys.flags.no_site and sys.flags.dont_write_bytecode and __debug__ and sys.version_info[:2]==(3,12)
    if sys.argv[1:]==['prepare']:print(START,END,sha(Path(__file__).resolve()))
    elif len(sys.argv)==3 and sys.argv[1]=='observe':collect(sys.argv[2])
    else:raise SystemExit('Invalid mode')
