"""PIP-388. Independent choices on completed histories and a separate cash-ledger stage."""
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
verified,START,END,NAMES,FEEDS,iso,Withheld,money,table=(
    lib[k] for k in ('verified','START','END','NAMES','FEEDS','iso','Withheld','money','table'))
CHOICES='decision kucoin binance'.split()
RANKS='feed decision rising down_hours BNB BTC ETH SOL TAO XRP ZEC maximum ties winner'.split()
HOURS='feed symbol hour open low close'.split()
TABLES=dict(lib['TABLES'],BestMonth='window feed micro month removed no_month'.split(),
            Months='window feed micro month sales net'.split())
SLOTS=range(START['full'],END,6)
assert len(SLOTS)==1948 and SLOTS[-488:]==range(START['restart'],END,6)
assert NAMES==RANKS[4:11] and list(FEEDS)==CHOICES[1:]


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


def choose(tapes,d):
    assert set(tapes)==set(NAMES)
    series={}
    for name in NAMES:
        try:
            values=[tapes[name][t] for t in range(d-168,d)]
        except KeyError as exc:
            raise Withheld(d,'missing close '+name) from exc
        if any(v is None or v<=0 for v in values):
            raise Withheld(d,'bad close '+name)
        series[name]=values[-25:]
    rising=sum(x[-1]>x[0] for x in series.values())
    # Each decline counts toward the same hourly market cross-section.
    # Flats contribute neither a decline nor a point.
    falling=Counter()
    up={}
    for s,v in series.items():
        signs=[(after>before)-(after<before) for before,after in zip(v,v[1:])]
        assert len(signs)==24
        falling.update(i for i,sign in enumerate(signs) if sign<0)
        up[s]={i for i,sign in enumerate(signs) if sign>0}
    down={i for i,n in falling.items() if n>=4}
    points={s:len(down&up[s]) for s in NAMES}
    high=max(points.values())
    leaders=[s for s in NAMES if points[s]==high]
    winner=leaders[0] if rising>=4 and high>0 and len(leaders)==1 else ''
    return dict(rising=rising,down_hours=len(down),**points,maximum=high,ties=len(leaders),winner=winner)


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
        for d in SLOTS:
            result=choose(tapes,d)
            rankings.append(dict(feed=feed,decision=iso(d),**result))
            choices[d]=slots[d][feed]=result['winner']
        del tapes
        for s,h in needed(choices):
            op,_,low,cl=bars[s][h]
            hours.append(dict(feed=feed,symbol=s,hour=iso(h),open=format(op,'f'),
                              low=format(low,'f'),close=format(cl,'f')))
        del bars
        for label,start in START.items():
            counts=Counter(v for d,v in choices.items() if d>=start)
            print(feed,label,'kept',sum(n for k,n in counts.items() if k),'blank',counts[''])
    assert len(rankings)==3896
    files={'Choices.csv':export('Choices.csv',list(slots.values()),CHOICES,create),
           'Ranks.csv':export('Ranks.csv',rankings,RANKS,create),
           'Hours.csv':export('Hours.csv',hours,HOURS,create)}
    sizes={'Choices.csv':len(slots),'Ranks.csv':len(rankings),'Hours.csv':len(hours)}
    print('Scheduled.json',report('Scheduled.json',dict(files=files,sizes=sizes),create))


def read_schedule(pin):
    receipts=json.loads(verified(HERE/'Scheduled.json',pin))
    def rows(name):
        return table(HERE/name,receipts['files'][name])
    picks={f:{} for f in FEEDS}
    for d,r in zip(SLOTS,rows('Choices.csv'),strict=True):
        assert r['decision']==iso(d)
        for f in FEEDS:
            assert r[f] in ('',*NAMES)
            picks[f][d]=r[f]
    expected=((f,d) for f in FEEDS for d in SLOTS)
    for (f,d),r in zip(expected,rows('Ranks.csv'),strict=True):
        assert (f,iso(d),picks[f][d])==(r['feed'],r['decision'],r['winner'])
        up,down=int(r['rising']),int(r['down_hours'])
        assert 0<=up<=7 and 0<=down<=24
        values=[int(r[s]) for s in NAMES]
        assert all(0<=x<=down for x in values) and sum(values)<=3*down
        top=max(values)
        n=values.count(top)
        assert top==int(r['maximum']) and n==int(r['ties'])
        assert r['winner']==(NAMES[values.index(top)] if up>=4 and top>0 and n==1 else '')
    tapes={f:{} for f in FEEDS}
    labels=((f,s,h) for f in FEEDS for s,h in needed(picks[f]))
    for (f,s,h),r in zip(labels,rows('Hours.csv'),strict=True):
        assert (f,s,iso(h))==(r['feed'],r['symbol'],r['hour'])
        op,low,close=(F(r[k]) for k in ('open','low','close'))
        assert 0<low<=min(op,close)
        tapes[f][s,h]=op,low,close
    assert sum(map(len,tapes.values()))==receipts['sizes']['Hours.csv']
    return picks,tapes


def remove_month(sales,cash,months):
    net=Counter(dict.fromkeys(months,F(0)))
    count=Counter()
    for trade in sales:
        assert trade['exit'].endswith('Z')
        label=trade['exit'][:7]
        assert label in net
        net[label]+=trade['net']
        count[label]+=1
    assert sum(net.values(),F(8))==cash
    biggest=max([F(0),*net.values()])
    label=min(k for k in net if net[k]==biggest) if biggest else ''
    assert cash-biggest==8+sum(r['net'] for r in sales if r['exit'][:7]!=label)
    return dict(month=label,removed=biggest,no_month=cash-biggest),[
        dict(month=k,sales=count[k],net=net[k]) for k in sorted(net)]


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
                calendar=sorted({iso(d)[:7] for d in range(start,END,6)})
                assert len(calendar)==(16 if w=='full' else 4)
                row,months=remove_month(s,a['cash'],calendar)
                results['BestMonth'].append(dict(window=w,feed=f,micro=m,**row))
                results['Months'].extend(dict(window=w,feed=f,micro=m,**x) for x in months)
                counts.update(n)
                if a['cash']>max(8,ref['control'],ref['passive']) and (
                    w!='full' or len(s)>=100 and min(a['no_best'],a['no_asset'])>8):
                    passed.append((w,f,m))
                print(w,f,m,len(s),money(a['cash']),money(a['cash']-ref['control']),'ZEC',
                      money(sum((r['net'] for r in s if r['symbol']=='ZEC'),F(0))),
                      'month',row['month'],money(row['no_month']),dict(n))
    assert len(results['Accounts'])==len(results['BestMonth'])==8 and len(results['Reviews'])==9744
    assert len(results['Months'])==80
    assert sum(n for k,n in counts.items() if k.endswith('_ok'))==len(results['Sales'])
    assert sum(n for k,n in counts.items() if not k.startswith('overlap_'))==len(cache)
    files={k+'.csv':export(k+'.csv',r,TABLES[k],create) for k,r in results.items()}
    sizes={k+'.csv':len(r) for k,r in results.items()}
    doc=dict(files=files,sizes=sizes,inputs=dict(arithmetic=sealed,scheduled=scheduled,lead=lead),
             reuse=counts,passed=passed,usage='Historical only. Overlapping start dates.')
    print('Receipt.json',report('Receipt.json',doc,create),'qualifying',passed)


def synthetic():
    d=240
    def flat():
        return {s:{t:F(100) for t in range(d-168,d)} for s in NAMES}
    blank=choose(flat(),d)
    assert blank['down_hours']==blank['maximum']==blank['rising']==0 and blank['ties']==7 and not blank['winner']
    for candidate in NAMES:
        rest=[s for s in NAMES if s!=candidate]
        p=flat()
        for s in rest[:4]:
            p[s][d-24]=F(99)
            p[s][d-1]=F(105)
        r=choose(p,d)
        assert r['rising']==4 and r['down_hours']==1 and r['ties']==7 and not r['winner']
        p[candidate][d-24]=F(100)+F(1,10**24)
        p[candidate][d-1]=F(95)
        r=choose(p,d)
        assert r['winner']==candidate and r['maximum']==r['ties']==r[candidate]==1
        p[rest[0]][d-1]=F(100)
        assert choose(p,d)==dict(r,rising=3,winner='')
        p[rest[0]][d-1]=F(105)
        p[rest[4]][d-24]=F(101)
        assert choose(p,d)==dict(r,winner='',ties=2,**{rest[4]:1})
        p[rest[4]][d-24]=F(100)
        p[rest[0]][d-24]=F(100)
        t=choose(p,d)
        assert t['down_hours']==0 and t['maximum']==0 and t['ties']==7 and not t['winner']
        p[rest[0]][d-24]=F(99)
        for s in rest[:4]:
            p[s][d-2]=F(110)
        p[candidate][d-2]=F(90)
        t=choose(p,d)
        assert t['down_hours']==2 and t[candidate]==2 and t['winner']==candidate
        for s in NAMES:
            p[s][d-26]=F(1)
            p[s][d]=F(1)
            p[s][d+1]=F(9999)
        assert choose(p,d)==t
        for h in (d-168,d-25,d-1):
            v=p[candidate].pop(h)
            try:
                choose(p,d)
            except Withheld:
                pass
            else:
                raise AssertionError('Missing required close accepted')
            p[candidate][h]=v
    months=['2025-08','2025-09','2025-10']
    sales=[dict(entry='2025-08-31T23:00Z',exit='2025-09-01T23:00Z',net=F('.08')),
           dict(entry='2025-08-15T01:00Z',exit='2025-08-16T01:00Z',net=F('.10')),
           dict(entry='2025-08-11T01:00Z',exit='2025-08-12T01:00Z',net=F('-.02'))]
    best,rows=remove_month(sales,F('8.16'),months)
    assert best==dict(month='2025-08',removed=F('.08'),no_month=F('8.08')) and rows[2]['sales']==0
    assert remove_month(sales[-1:],F('7.98'),months)[0]==dict(month='',removed=0,no_month=F('7.98'))
    print('Exact sign tests for seven winners, ties, endpoints, 3/4 boundaries, gap rejection, future invariance and exit months passed')


def freeze(plan,create):
    verified(HERE.parent/'Plan.md',plan)
    doc=dict(plan=plan,program=sha256(Path(__file__).read_bytes()).hexdigest(),pricer=CODE,
             pins=lib['PINS'],control=prior['CONTROL'],starts=START,end=END,
             fields=[CHOICES,RANKS,HOURS,TABLES],fees=[0,200],warmup=168)
    return report('Frozen.json',doc,create)


if __name__=='__main__':
    if not (__debug__ and sys.dont_write_bytecode and sys.flags.isolated and sys.flags.no_site
            and sys.version_info[:2]==(3,12)):
        raise SystemExit('Use Python 3.12 -B -I -S')
    action,*args=sys.argv[1:]
    assert action in ('test','seal','choices','score','verify')
    synthetic()
    prior['synthetic']()
    if action=='seal':
        print('Frozen.json',freeze(args[0],True))
    elif action!='test':
        assert freeze(args[0],False)==args[1]
        try:
            if action=='choices':
                reconstruct(True)
            else:
                funded(action=='score',*args[1:])
        except Withheld as err:
            save('Withheld.txt',(str(err)+'\n').encode('ascii'),True)
            raise
