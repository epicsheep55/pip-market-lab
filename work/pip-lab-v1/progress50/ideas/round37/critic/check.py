"""PIP-359 independent choice reconstruction. No orders or funded results."""
from bisect import bisect_right
from collections import Counter
from fractions import Fraction as F
from hashlib import sha256
from io import StringIO
from pathlib import Path
import csv,json,runpy,sys

HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[2]
LOADER=ROOT/'ideas/round25/critic/check.py'
PRIOR='32b99786e4cd71670de07eb42bf6cc2de9db7fa1fb1e3706818f1c358e3be892'
assert sha256(LOADER.read_bytes()).hexdigest()==PRIOR
lib=runpy.run_path(str(LOADER))
START,FIRST,END,NAMES,FEEDS,verified,iso,Withheld=(lib[k] for k in (
    'START','FIRST','END','NAMES','FEEDS','verified','iso','Withheld'))
SCHEDULE='decision kucoin binance'.split()
RANKS='feed decision risers decliners lowest ties symbol'.split()
HOURS='feed symbol hour open low close'.split()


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
        out.writerow({k:lib['money'](v) for k,v in row.items()})
    pin=save(name,buf.getvalue().encode('ascii'),create)
    print(name,len(rows),pin)
    return pin


def choose(prices,d):
    """Only bars labeled D-168 through D-1. Compare ratios before any rounding."""
    assert set(prices)==set(NAMES)
    risers=0
    ranks={}
    for name in NAMES:
        history=prices[name]
        try:
            samples=[history[t] for t in range(d-168,d)]
        except KeyError as e:
            raise Withheld(d,'missing close '+name) from e
        if any(x is None or x<=0 for x in samples):
            raise Withheld(d,'invalid close '+name)
        # Negative indexing is relative to the review. -1 is D-1, -25 is D-25.
        risers+=int(samples[-1]>samples[-25])
        if samples[-1]>=samples[-7]:
            continue
        # Divide the newest price by each block's own start. Ranking price
        # relatives is exactly equivalent to ranking arithmetic returns.
        series=samples[-151::6]
        assert len(series)==26 and series[-1]==samples[-1] and series[-2]==samples[-7]
        ratios=[F(b,a) for a,b in zip(series,series[1:])]
        ranks[name]=bisect_right(sorted(ratios[:-1]),ratios[-1])
        assert 0<=ranks[name]<=24
    best=min(ranks.values(),default='')
    winners=[s for s,value in ranks.items() if value==best]
    selected=winners[0] if risers>=4 and len(winners)==1 else ''
    return dict(risers=risers,decliners=len(ranks),lowest=best,ties=len(winners),symbol=selected)


def reconstruct(create):
    calendar=range(START['full'],END,6)
    assert len(calendar)==1948 and list(calendar)[-488:]==list(range(START['restart'],END,6))
    schedule={d:dict(decision=iso(d)) for d in calendar}
    ranks=[]
    hours=[]
    for feed in FEEDS:
        prices={}
        bars={}
        for name,raw in lib['prices'](feed):
            lib['Market'](raw)
            assert name not in prices
            prices[name]={h:F(row[3]) for h,row in raw.items()}
            bars[name]=raw
            del raw
        for d in calendar:
            detail=choose(prices,d)
            schedule[d][feed]=detail['symbol']
            ranks.append(dict(feed=feed,decision=iso(d),**detail))
        del prices
        # Copy the requested labels once, without checking affordability or
        # calculating a stop or cash result. No future field enters choose().
        needed=set()
        for d in calendar:
            s=schedule[d][feed]
            if s and d+25<END:
                needed.add((s,d-1))
                needed.update((s,t) for t in range(d+1,d+26))
        for s,t in sorted(needed):
            op,_,low,cl=bars[s][t]
            hours.append(dict(feed=feed,symbol=s,hour=iso(t),open=format(op,'f'),
                              low=format(low,'f'),close=format(cl,'f')))
        del bars
        for label,start in START.items():
            stats=Counter(schedule[d][feed] for d in calendar if d>=start)
            print(feed,label,'selected',sum(v for k,v in stats.items() if k),'blank',stats[''])
    assert len(ranks)==len({(r['feed'],r['decision']) for r in ranks})==3896
    pins={'Schedule.csv':export('Schedule.csv',list(schedule.values()),SCHEDULE,create),
          'Ranks.csv':export('Ranks.csv',ranks,RANKS,create)}
    pins['Hours.csv']=export('Hours.csv',hours,HOURS,create)
    print('Scheduled.json',report('Scheduled.json',dict(files=pins,sizes={
        'Schedule.csv':1948,'Ranks.csv':3896,'Hours.csv':len(hours)}),create))


def synthetic():
    d=240
    def fixture():
        p={s:{t:F(100) for t in range(d-168,d)} for s in NAMES}
        for name in NAMES[:4]:
            p[name][d-1]=F(105)
        return p
    p=fixture()
    assert choose(p,d)==dict(risers=4,decliners=0,lowest='',ties=0,symbol='')
    a,b,c=NAMES[-3:]
    p[a][d-1]=F(90)
    assert choose(p,d)==dict(risers=4,decliners=1,lowest=0,ties=1,symbol=a)
    p[b][d-1]=F(99)
    assert choose(p,d)==dict(risers=4,decliners=2,lowest=0,ties=2,symbol='')
    # Equality counts. This dip at D-145 uses the oldest allowed denominator.
    p[a][d-145]=F(90)
    assert choose(p,d)==dict(risers=4,decliners=2,lowest=0,ties=1,symbol=b)
    p[NAMES[0]][d-1]=F(100)
    assert choose(p,d)==dict(risers=3,decliners=2,lowest=0,ties=1,symbol='')
    p[NAMES[0]][d-1]=F(100)+F(1,10**24)
    p[a][d-145]=F(90)+F(1,10**24)
    assert choose(p,d)['ties']==2
    p[a][d-145]=F(90)-F(1,10**24)
    assert choose(p,d)['symbol']==b
    for s in NAMES:
        p[s][d]=F(1)
        p[s][d+1]=F(99999)
        p[s][d-157]=F(99999)
    assert choose(p,d)==dict(risers=4,decliners=2,lowest=0,ties=1,symbol=b)
    # A 24-hour riser can still qualify as a six-hour decliner.
    p=fixture()
    p[NAMES[0]][d-7]=F(106)
    assert choose(p,d)['symbol']==NAMES[0]
    p=fixture()
    p[c][d-1]=F(90)
    for n in range(25):
        p[c][d-7-6*n]=F(100*2**n)
    assert choose(p,d)==dict(risers=4,decliners=1,lowest=24,ties=1,symbol=c)
    for n in range(25):
        p=fixture()
        p[c][d-1]=F(90)
        p[c][d-7]=F(100)
        for j in range(1,25):
            p[c][d-7-6*j]=F(100*2**min(n,j))
        assert choose(p,d)['lowest']==n
    # The exact comparison must be invariant to changing one coin's price unit.
    p=fixture()
    p[a][d-1]=F(91)
    p[b][d-1]=F(99)
    p[a][d-145]=F(86)
    expected=choose(p,d)
    assert expected==dict(risers=4,decliners=2,lowest=0,ties=1,symbol=b)
    for i,s in enumerate(NAMES):
        p[s]={t:q*F(17,53+i) for t,q in p[s].items()}
    assert choose(p,d)==expected
    for s in NAMES:
        for h in (d-168,d-151,d-25,d-7,d-1):
            p=fixture()
            del p[s][h]
            try:
                choose(p,d)
            except Withheld:
                pass
            else:
                raise AssertionError('missing close accepted')
    print('Exact ranks 0 to 24, ties, market boundaries, prior endpoints, future changes and 35 gaps passed')


def freeze(plan,create):
    verified(HERE.parent/'Plan.md',plan)
    doc=dict(plan=plan,code=sha256(Path(__file__).read_bytes()).hexdigest(),loader=PRIOR,
             pins=lib['PINS'],starts=START,end=END,warmup=168,fields=[SCHEDULE,RANKS,HOURS])
    return report('Frozen.json',doc,create)


if __name__=='__main__':
    if not (__debug__ and sys.dont_write_bytecode and sys.flags.isolated and sys.flags.no_site
            and sys.version_info[:2]==(3,12)):
        raise SystemExit('Use Python 3.12 -B -I -S')
    action,*args=sys.argv[1:]
    assert action in ('test','seal','schedule','verify')
    synthetic()
    if action=='seal':
        print('Frozen.json',freeze(args[0],True))
    elif action!='test':
        assert freeze(args[0],False)==args[1]
        try:
            reconstruct(action=='schedule')
        except Withheld as err:
            save('Withheld.txt',(str(err)+'\n').encode('ascii'),True)
            raise
