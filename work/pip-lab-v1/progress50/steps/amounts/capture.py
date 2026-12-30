"""PIP-414. One guarded observation; the other commands run only on static or sealed inputs."""
from pathlib import Path
from hashlib import sha256
from datetime import datetime,timezone
from decimal import Decimal as D
from collections import Counter
import sys,runpy,time,json
F=Path(__file__).resolve().parent
H=F.parent/'grouping'/'read.py'
PLAN='36ee8c52c130ff35449d29bde8324f1666f9cfba2a2e072b730e53d2f1a3a084'
OLD='a3cd687f3d5d76b4fd3b95a5d80c68ba11d0ec88521c8ffd93e2c8d1693fcd8f'
START=int(datetime(2026,12,30,1,tzinfo=timezone.utc).timestamp())
END=START+1800
FIELDS=('verified','migration','rug','macro','veto','quote','quote_reason','impact_kind','band','side',
        'route_also','exit_skipped','amount','fee','back')
def blob(path):
    assert path.resolve()==path and path.is_file() and 0<path.stat().st_size<4_000_000
    return path.read_bytes()
def h(p):return sha256(blob(p)).hexdigest()
def dump(p):return (json.dumps(p,sort_keys=True,allow_nan=False,indent=2)+'\n').encode()
def put(name,doc):
    dest=F/(name+'.json')
    assert dest.resolve()==dest and dest.parent==F
    with dest.open('xb')as f:f.write(dump(doc))
    return h(dest)
def load(name):
    b=blob(F/(name+'.json'))
    data=json.loads(b)
    assert dump(data)==b
    return data
def pins():
    assert h(H)==OLD and h(F/'Plan.md')==PLAN
    return dict(plan=PLAN,reader=OLD,program=h(Path(__file__).resolve()),start=START,end=END)
def setup():
    pins()
    base=runpy.run_path(str(H))
    a,f=base['readers']()
    a['review'].__globals__.update(START=START,END=END)
    a['f'].A,a['f'].B=START,END
    assert a['seals']() and a['d'].inputs()==a['d'].PINS
    return a,f
def compare(rows,verified):
    def market(x):return x['asset'],x['pool']
    visited={}
    for x in rows:visited.setdefault(market(x),[]).append(x)
    def flags(x):
        early=bool(verified(x) and x['migration']and x['rug'])
        return dict(preliminary=early,both_risk=x["rug"]and x["macro"]and not x["veto"],approved=early and x['macro'] and not x['veto'],usable=x['quote'])
    def totals(seq):
        return dict(rows=len(seq),markets=len({market(x)for x in seq}),verified=sum(verified(x)for x in seq),
              **{k:sum(flags(x)[k]for x in seq)for k in ('preliminary','both_risk','approved','usable')},
              quote_reasons=dict(Counter(x['quote_reason']for x in seq)))
    amounts=[x for x in rows if x['principal']==500000]
    pairs=[]
    for seq in visited.values():
        exact=[x for x in seq if x['principal']==500000]
        if not exact:continue
        z=exact[0]
        if len(exact)==1:
            pairs.append(dict(first=z['i'],second=None,kind='missing'))
            continue
        t=exact[1]
        middle=[x for x in seq if z['i']<x['i']<t['i']]
        assert all(s['principal']!=500000 for s in middle)
        def value(x,k):return verified(x)if k=='verified'else x[k]
        changed=[k for k in FIELDS if value(z,k)!=value(t,k)]
        clock=z['migration_at']!=t['migration_at']
        pairs.append(dict(first=z['i'],second=t['i'],kind='switch'if middle else 'direct',
            between=[m['i']for m in middle],elapsed=str(D(str(t['at']))-D(str(z['at']))),
            changed=changed,clock_only=clock and not changed,
            before=flags(z),after=flags(t)))
    pairs.sort(key=lambda v:v['first'])
    def section(kind):
        hits=[x for x in pairs if x['kind']==kind]
        def transitions(k):
            return dict(up=sum(not x['before'][k] and x['after'][k] for x in hits),
                        down=sum(x['before'][k] and not x['after'][k]for x in hits))
        return dict(markets=len(hits),changes=sum(bool(x['changed'])for x in hits),
                    time_only=sum(x['clock_only']for x in hits),
                    identical=sum(not x['changed']and not x['clock_only']for x in hits),
                    intermediate=sum(len(x['between'])for x in hits),
                    transitions={k:transitions(k)for k in ('preliminary','both_risk','approved','usable')})
    available=[x['i']for x in rows if flags(x)['approved']]
    single=sum(x['second']is None for x in pairs)
    types={k:section(k)for k in ('direct','switch')}
    assert len(pairs)==totals(amounts)['markets']==sum(x['markets']for x in types.values())+single
    assert all(x['markets']==x['changes']+x['time_only']+x['identical'] for x in types.values())
    return dict(all=totals(rows),exact50=totals(amounts),missing=single,pairs=pairs,types=types,
                qualifiers=available,first=available[0]if available else None,
                first50=bool(available and rows[available[0]]['principal']==500000),
                first_usable=bool(available and rows[available[0]]['quote']),
                switched_observed=types['switch']['markets']>0,
                orders=0,verified_trades=0,live_authority=False,automatic_credit=False)
def evaluate(rows,a,feed):
    assert 0<len(rows)<=2048
    assert all(r.keys()==feed['FIELDS']and all(type(v)in(int,float,bool,str,type(None)) and
               (type(v)is not str or len(v)<=64)for v in r.values())for r in rows)
    assert feed['from_bytes'](dump(rows))['rows']==rows
    orig=a['review'](rows)
    out=compare(rows,a['d'].verified)
    assert orig['first']==out['first'] and orig['qualified']==out['qualifiers']
    assert orig['first_50']==out['first50'] and orig['first_usable']==out['first_usable']
    assert orig['all']['markets_verified']==out['all']['verified'] and orig['guard']['rows']==out['all']['preliminary']
    assert orig['guard50']['rows']==out['exact50']['preliminary'] and orig['all']['usable']==out['all']['usable']
    out['coverage']=orig['coverage']
    return out
def capture(seal):
    assert len(seal)==64 and seal==h(Path(__file__).resolve())
    assert not any((F/(k+'.json')).exists()for k in ('Attempt','Rows','Missing','Study'))
    moment=time.time()
    assert END+30<=moment<END+600
    tag=put('Attempt',dict(when=moment,**pins()))
    try:
        a,feed=setup()
        f=a['f']
        f.disarmed()
        public=f.public_lines()
        rows,orig=a['project'](public)
        del public
        f.disarmed()
        assert pins()['program']==seal and a['seals']() and a['d'].inputs()==a['d'].PINS
        result=evaluate(rows,a,feed)
        assert result['qualifiers']==orig['qualified'] and result['coverage']==orig['coverage']
    except Exception as ex:
        print('unavailable',put('Missing',dict(attempt=tag,reason=type(ex).__name__,authority=False)))
        return
    key=put('Rows',rows)
    print('receipt',put('Study',dict(input=key,attempt=tag,disarmed_before=True,disarmed_after=True,
          public_only=True,result=result)),len(rows),len(result['qualifiers']))
def verify():
    att=load('Attempt')
    assert att==dict(when=att['when'],**pins()) and END+30<=att['when']<END+600
    assert not (F/'Missing.json').exists()
    a,f=setup()
    out=evaluate(load('Rows'),a,f)
    assert dump(load('Study'))==dump(dict(input=h(F/'Rows.json'),attempt=h(F/'Attempt.json'),
          disarmed_before=True,disarmed_after=True,public_only=True,result=out))
    return out
if __name__=='__main__':
    assert sys.flags.isolated and sys.flags.no_site and sys.flags.dont_write_bytecode and sys.version_info[:2]==(3,12)and __debug__
    if sys.argv[1:]==['prepare']:
        a,f=setup()
        print(pins()['program'],START,END,len(f['FIELDS']))
    elif sys.argv[1:]==['verify']:
        print(verify()['types'],h(F/'Study.json'))
    elif len(sys.argv)==3 and sys.argv[1]=='capture':
        capture(sys.argv[2])
    else:raise SystemExit('invalid action')
