"""PIP-371. Two-stage independent reconstruction with exact hourly fractions."""
from collections import Counter
from fractions import Fraction as F
from hashlib import sha256
from io import StringIO
from pathlib import Path
import csv,json,runpy,sys

HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[2]
PRICER=ROOT/'ideas/round37/critic/accounts.py'
CODE='f869293b472abbb7e051d58b767b82db404effe2c90216d0b05ccf3f5a1baf18'
assert sha256(PRICER.read_bytes()).hexdigest()==CODE
prior=runpy.run_path(str(PRICER))
lib=prior['lib']
verified,START,END,NAMES,FEEDS,iso,Withheld,money,table,TABLES=(
    lib[k] for k in ('verified','START','END','NAMES','FEEDS','iso','Withheld','money','table','TABLES'))
SCHEDULE='decision kucoin binance'.split()
RANKS='feed decision risers minimum_numerator minimum_denominator ties symbol'.split()
HOURS='feed symbol hour open low close'.split()
SLOTS=range(START['full'],END,6)
assert len(SLOTS)==1948 and SLOTS[-488:]==range(START['restart'],END,6)


def save(name,raw,create):
    path=HERE/name
    if create and not path.exists():
        with path.open('xb') as f:
            f.write(raw)
    assert path.read_bytes()==raw,name
    return sha256(raw).hexdigest()


def report(name,data,create):
    return save(name,(json.dumps(data,indent=2)+'\n').encode('ascii'),create)


def export(name,rows,columns,create):
    buf=StringIO(newline='')
    out=csv.DictWriter(buf,fieldnames=columns,lineterminator='\n')
    out.writeheader()
    for row in rows:
        assert set(row)==set(columns)
        out.writerow({k:money(v) for k,v in row.items()})
    pin=save(name,buf.getvalue().encode('ascii'),create)
    print(name,len(rows),pin)
    return pin


def six(arr):
    assert len(arr)==7
    return sum((F(b-a,a)**2 for a,b in zip(arr,arr[1:])),F(0))


def choose(tapes,d,blocks):
    assert set(tapes)==set(NAMES)
    risk={}
    risers=0
    for name in NAMES:
        prices=tapes[name]
        try:
            past=[prices[h] for h in range(d-168,d)]
        except KeyError as exc:
            raise Withheld(d,'missing close '+name) from exc
        if any(v is None or v<=0 for v in past):
            raise Withheld(d,'invalid close '+name)
        risers+=int(past[-1]>past[-25])
        # Each adjacent block shares a single endpoint. The 24 hourly
        # intervals are disjoint and span the labels D-25 through D-1.
        series=past[-25:]
        value=F(0)
        for i in (0,6,12,18):
            key=name,d-25+i
            if key not in blocks:
                blocks[key]=six(series[i:i+7])
            value+=blocks[key]
        risk[name]=value
        blocks.pop((name,d-25))
    minimum=min(risk.values())
    winners=[name for name in NAMES if risk[name]==minimum]
    return dict(risers=risers,minimum_numerator=minimum.numerator,minimum_denominator=minimum.denominator,
                ties=len(winners),symbol=winners[0] if len(winners)==1 and risers>=4 else '')


def needed(choices):
    rows=set()
    for d,s in choices.items():
        if s and d+25<END:
            rows.add((s,d-1))
            rows.update((s,h) for h in range(d+1,d+26))
    return sorted(rows)


def reconstruct(create):
    slots={d:dict(decision=iso(d)) for d in SLOTS}
    rankings=[]
    hours=[]
    for feed in FEEDS:
        tapes={}
        bars={}
        for name,raw in lib['prices'](feed):
            lib['Market'](raw)
            assert name not in tapes
            tapes[name]={t:F(vals[3]) for t,vals in raw.items()}
            bars[name]=raw
            del raw
        choices={}
        blocks={}
        for d in SLOTS:
            result=choose(tapes,d,blocks)
            rankings.append(dict(feed=feed,decision=iso(d),**result))
            choices[d]=slots[d][feed]=result['symbol']
        del tapes,blocks
        # Transfer only the relevant dated labels. No eligibility or account
        # computation takes place during this first archive pass.
        for s,h in needed(choices):
            op,_,low,cl=bars[s][h]
            hours.append(dict(feed=feed,symbol=s,hour=iso(h),open=format(op,'f'),
                              low=format(low,'f'),close=format(cl,'f')))
        del bars
        for label,start in START.items():
            counts=Counter(v for d,v in choices.items() if d>=start)
            print(feed,label,'kept',sum(n for k,n in counts.items() if k),'blank',counts[''])
    assert len(rankings)==3896
    files={'Schedule.csv':export('Schedule.csv',list(slots.values()),SCHEDULE,create),
           'Ranks.csv':export('Ranks.csv',rankings,RANKS,create),
           'Hours.csv':export('Hours.csv',hours,HOURS,create)}
    sizes={'Schedule.csv':len(slots),'Ranks.csv':len(rankings),'Hours.csv':len(hours)}
    print('Scheduled.json',report('Scheduled.json',dict(files=files,sizes=sizes),create))


def read_schedule(pin):
    receipts=json.loads(verified(HERE/'Scheduled.json',pin))
    def rows(name):
        return table(HERE/name,receipts['files'][name])
    picks={f:{} for f in FEEDS}
    for d,r in zip(SLOTS,rows('Schedule.csv'),strict=True):
        assert r['decision']==iso(d)
        for f in FEEDS:
            assert r[f] in ('',*NAMES)
            picks[f][d]=r[f]
    expected=((f,d) for f in FEEDS for d in SLOTS)
    for (f,d),r in zip(expected,rows('Ranks.csv'),strict=True):
        assert (f,iso(d),picks[f][d])==(r['feed'],r['decision'],r['symbol'])
        n,k=int(r['minimum_numerator']),int(r['minimum_denominator'])
        assert n>=0 and k>0 and F(n,k).as_integer_ratio()==(n,k)
        ties,risers=int(r['ties']),int(r['risers'])
        assert 1<=ties<=7 and 0<=risers<=7 and bool(r['symbol'])==(risers>=4 and ties==1)
    tapes={f:{} for f in FEEDS}
    labels=((f,s,h) for f in FEEDS for s,h in needed(picks[f]))
    for (f,s,h),r in zip(labels,rows('Hours.csv'),strict=True):
        assert (f,s,iso(h))==(r['feed'],r['symbol'],r['hour'])
        op,low,close=(F(r[k]) for k in ('open','low','close'))
        assert 0<low<=min(op,close)
        tapes[f][s,h]=op,low,close
    assert sum(map(len,tapes.values()))==receipts['sizes']['Hours.csv']
    return picks,tapes


def synthetic():
    d=240
    def blank():
        return {s:{h:F(100) for h in range(d-168,d)} for s in NAMES}
    p=blank()
    assert choose(p,d,{})==dict(risers=0,minimum_numerator=0,minimum_denominator=1,ties=7,symbol='')
    for position,candidate in enumerate(NAMES):
        p=blank()
        others=[s for s in NAMES if s!=candidate]
        for i,name in enumerate(others):
            p[name][d-1]=F(120 if i<4 else 80)
        # A flat or falling candidate can win. A three-riser market still
        # records its true minimum and ties before abstaining.
        assert choose(p,d,{})==dict(risers=4,minimum_numerator=0,minimum_denominator=1,ties=1,symbol=candidate)
        p[candidate][d-1]=F(90)
        baseline=dict(risers=4,minimum_numerator=1,minimum_denominator=100,ties=1,symbol=candidate)
        assert choose(p,d,{})==baseline
        p[others[0]][d-1]=F(80)
        assert choose(p,d,{})==dict(baseline,risers=3,symbol='')
        p[others[0]][d-1]=F(110)
        assert choose(p,d,{})==dict(baseline,ties=2,symbol='')
        p[others[0]][d-1]=F(110)+F(1,10**24)
        assert choose(p,d,{})==baseline
        p[others[0]][d-1]=F(110)-F(1,10**24)
        assert choose(p,d,{})['symbol']==others[0]
        p[others[0]][d-1]=F(120)
        p[candidate][d-1]=F(100)
        p[candidate][d-24]=F(110)
        # Both returns must use the correct starting price.
        expected=F(1,100)+F(1,121)
        r=choose(p,d,{})
        assert r['symbol']==candidate and F(r['minimum_numerator'],r['minimum_denominator'])==expected
        p[candidate][d-26]=F(1)
        p[candidate][d]=F(1)
        p[candidate][d+1]=F(10000)
        for s in NAMES:
            p[s]={h:v*F(position+1,31) for h,v in p[s].items()}
        assert choose(p,d,{})==r
        for h in (d-168,d-25,d-1):
            old=p[candidate].pop(h)
            try:
                choose(p,d,{})
            except Withheld:
                pass
            else:
                raise AssertionError('Missing history accepted')
            p[candidate][h]=old
    p={s:{h:F(99+(h*h+11*j*h)%41,5+j) for h in range(d-168,d+60)} for j,s in enumerate(NAMES)}
    blocks={}
    for t in range(d,d+60,6):
        calc=choose(p,t,blocks)
        assert len(blocks)==21 and calc==choose(p,t,{})
        values={s:sum(((q[t-i]/q[t-i-1]-1)**2 for i in range(1,25)),F(0)) for s,q in p.items()}
        assert min(values.values()).as_integer_ratio()==(calc['minimum_numerator'],calc['minimum_denominator'])
        assert sum(v==min(values.values()) for v in values.values())==calc['ties']
    print('Seven winners, market and tie boundaries, fraction precision, missing closes, cutoff and fresh versus rolling ranks passed.')


def freeze(plan,create):
    verified(HERE.parent/'Plan.md',plan)
    doc=dict(plan=plan,program=sha256(Path(__file__).read_bytes()).hexdigest(),pricer=CODE,
             pins=lib['PINS'],control=prior['CONTROL'],starts=START,end=END,
             fields=[SCHEDULE,RANKS,HOURS,TABLES],fees=[0,200],warmup=168)
    return report('Frozen.json',doc,create)


def funded(create,sealed,scheduled,lead):
    verified(HERE.parent/'Freeze.json',lead)
    picks,data=read_schedule(scheduled)
    benchmark=prior['controls']()
    raw=lib['sealed']('teams/quantity_hold/Rules.json')
    assert set(raw)==set(NAMES)
    rules={s:{k:F(x) for k,x in r.items()} for s,r in raw.items()}
    results={name:[] for name in TABLES}
    cache={}
    counts=Counter()
    passed=[]
    for w,start in START.items():
        for f in FEEDS:
            for m in (0,200):
                ref=benchmark[w,f,m]
                a,s,v,n=prior['settle'](start,END,w,f,m,picks[f],rules,data[f],ref,cache)
                results['Accounts'].append(a)
                results['Sales'].extend(s)
                results['Reviews'].extend(v)
                counts.update(n)
                if a['cash']>max(8,ref['control'],ref['passive']) and (
                    w!='full' or len(s)>=100 and min(a['no_best'],a['no_asset'])>8):
                    passed.append((w,f,m))
                print(w,f,m,len(s),money(a['cash']),money(a['cash']-ref['control']),'ZEC',
                      money(sum((r['net'] for r in s if r['symbol']=='ZEC'),F(0))),dict(n))
    assert len(results['Accounts'])==8 and len(results['Reviews'])==9744
    assert sum(n for k,n in counts.items() if k.endswith('_ok'))==len(results['Sales'])
    assert sum(n for k,n in counts.items() if not k.startswith('overlap_'))==len(cache)
    files={k+'.csv':export(k+'.csv',r,TABLES[k],create) for k,r in results.items()}
    sizes={k+'.csv':len(r) for k,r in results.items()}
    doc=dict(files=files,sizes=sizes,inputs=dict(arithmetic=sealed,scheduled=scheduled,lead=lead),
             reuse=counts,passed=passed,usage='Historical only. Overlapping start dates.')
    print('Receipt.json',report('Receipt.json',doc,create),'qualifying',passed)


if __name__=='__main__':
    if not (__debug__ and sys.dont_write_bytecode and sys.flags.isolated and sys.flags.no_site
            and sys.version_info[:2]==(3,12)):
        raise SystemExit('Use Python 3.12 -B -I -S')
    action,*args=sys.argv[1:]
    assert action in ('test','seal','schedule','score','verify')
    synthetic()
    prior['synthetic']()
    if action=='seal':
        print('Frozen.json',freeze(args[0],True))
    elif action!='test':
        assert freeze(args[0],False)==args[1]
        try:
            if action=='schedule':
                reconstruct(True)
            else:
                funded(action=='score',*args[1:])
        except Withheld as e:
            save('Withheld.txt',(str(e)+'\n').encode('ascii'),True)
            raise
