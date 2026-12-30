"""PIP-419. Independent choices on completed histories and a separate cash-ledger stage."""
from collections import Counter
from fractions import Fraction as F
from hashlib import sha256
from math import floor,ceil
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
RANKS='feed decision candidate base extra winner'.split()
HOURS='feed symbol hour open low close'.split()
TABLES=dict(lib['TABLES'],BestMonth='window feed micro month removed no_month'.split(),
            Months='window feed micro month sales net'.split())
SLOTS=range(START['full'],END,6)
assert len(SLOTS)==1948 and SLOTS[-488:]==range(START['restart'],END,6)
assert NAMES=='BNB BTC ETH SOL TAO XRP ZEC'.split() and list(FEEDS)==CHOICES[1:]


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


OLD=ROOT/'ideas/round47/critic'
ORIGINAL={'Choices.csv':'a6f95f569a17602519bd9ffe4b01dce407a70d57da38c93bf716b7fa827691e7',
          'Ranks.csv':'4a0fc7a83252a6465d63b45d6e79cbfe911d28c5d20cdd2d043b45857f0c8355',
          'Hours.csv':'75538133b6b2a8f9986de16a277a78515bcd4b953b930fc5f29aedfbd4334b57'}
GUARD='feed decision symbol micro prior latest status units buy sell debit credit net'.split()
COSTS=(0,200)


def sizes():
    raw=lib['sealed']('teams/quantity_hold/Rules.json')
    assert set(raw)==set(NAMES)
    return {s:{k:F(x) for k,x in r.items()} for s,r in raw.items()}


def admit(r,q,p):
    return (q>=r['minimum'] and q<=r['maximum'] and p>0 and
            (q/r['step']).denominator==(p/r['tick']).denominator==1 and
            r['quote_min']<=q*p<=r['quote_max'] and q*p>=r['min_funds'])


def hurdle(r,early,late,m):
    # A closed-endpoint calculation only. No opening, stop path or account state.
    assert m in COSTS and early>0 and late>0
    rate=F(m,10**6)
    tick,step=r['tick'],r['step']
    buy=ceil(early*1001/(1000*tick))*tick
    unit_count=floor((620000-m)/(10**3*1001*step*buy))
    q=step*unit_count
    charge=q*buy*1001/1000+rate
    stress=floor(buy*85*999/(100000*tick))*tick
    eligible=(q*buy>=F(42,100) and admit(r,q,buy) and admit(r,q,stress))
    assert stress==lib['bid'](r,buy*F(85,100))
    assert (lib['gate'](r,early,F(62,100),rate)==((q,buy,charge) if eligible else None))
    reject=dict.fromkeys(GUARD[-6:],'')
    if not eligible:
        return dict(status='buy',**reject)
    assert charge<=F('.62')<charge+step*buy*F('1.001')
    sell=floor(late*999/(1000*tick))*tick
    assert sell==lib['bid'](r,late) and admit(r,q,sell)==lib['valid'](r,q,sell)
    if not admit(r,q,sell):
        return dict(status='sell',**reject)
    credit=q*sell*999/1000-rate
    delta=q*(sell*999-buy*1001)/1000-2*rate
    assert credit-charge==delta
    return dict(status='pass' if delta>0 else 'nonpositive',units=q,buy=buy,sell=sell,
                debit=charge,credit=credit,net=delta)


def evaluate(f,d,candidate,early,late,r):
    key=dict(feed=f,decision=iso(d))
    if not candidate:
        assert early is late is r is None
        return dict(**key,candidate='',base='blank',extra='blank',winner=''),[]
    if early is None or late is None or early<=0 or late<=0:
        raise Withheld(d,'missing or invalid endpoint for '+candidate)
    rows=[dict(**key,symbol=candidate,micro=m,prior=early,latest=late,
               **hurdle(r,early,late,m)) for m in COSTS]
    a,b=(row['status'] for row in rows)
    chosen=candidate if a==b=='pass' else ''
    return dict(**key,candidate=candidate,base=a,extra=b,winner=chosen),rows


def extract(f,d,tapes,rules):
    historical=choose(tapes,d)
    symbol=historical['winner']
    args=(tapes[symbol][d-25],tapes[symbol][d-1],rules[symbol]) if symbol else (None,)*3
    rank,rows=evaluate(f,d,symbol,*args)
    return historical,rank,rows


def oldrows(name):
    return table(OLD/name,ORIGINAL[name])


def audit_overlap(hours):
    target={(r['feed'],r['symbol'],r['hour']):r for r in hours}
    assert len(target)==len(hours)
    count=0
    for r in oldrows('Hours.csv'):
        key=r['feed'],r['symbol'],r['hour']
        if key in target:
            assert target.pop(key)==r,key
            count+=1
    assert count==len(hours) and not target
    return dict(round47=count,distinct_matches=count,other_required_hours=0)


def needed(choices):
    rows=set()
    for d,s in choices.items():
        if s and d+25<END:
            rows.add((s,d-1))
            rows.update((s,h) for h in range(d+1,d+26))
    return sorted(rows)


def reconstruct(create):
    slots={d:dict(decision=iso(d)) for d in SLOTS}
    rules=sizes()
    rankings,guards,hours=[],[],[]
    history=[]
    for f in FEEDS:
        tapes={}
        bars={}
        for name,raw in lib['prices'](f):
            lib['Market'](raw)
            assert name not in tapes
            if not all(x.is_finite() for values in raw.values() for x in values):
                raise Withheld(SLOTS[0],'nonfinite price '+name)
            tapes[name]={t:F(vals[3]) for t,vals in raw.items()}
            bars[name]=raw
            del raw
        choices={}
        for d in SLOTS:
            old,row,g=extract(f,d,tapes,rules)
            history.append(dict(feed=f,decision=iso(d),**old))
            rankings.append(row)
            guards.extend(g)
            choices[d]=slots[d][f]=row['winner']
        del tapes
        for s,h in needed(choices):
            op,_,low,cl=bars[s][h]
            hours.append(dict(feed=f,symbol=s,hour=iso(h),open=format(op,'f'),
                              low=format(low,'f'),close=format(cl,'f')))
        del bars
        for window,start in START.items():
            subset=[r for r in rankings if r['feed']==f and r['decision']>=iso(start)]
            print(f,window,'kept',sum(bool(r['winner']) for r in subset),
                  'base,extra',dict(Counter((r['base'],r['extra']) for r in subset)))
    assert len(history)==len(rankings)==3896
    for old,calc in zip(oldrows('Ranks.csv'),history,strict=True):
        assert old=={k:str(v) for k,v in calc.items()},old
    assert len(guards)==2*sum(bool(r['candidate']) for r in rankings)
    overlap=audit_overlap(hours)
    outputs={'Choices.csv':(list(slots.values()),CHOICES),'Ranks.csv':(rankings,RANKS),
             'Guard.csv':(guards,GUARD),'Hours.csv':(hours,HOURS)}
    files={k:export(k,rows,cols,create) for k,(rows,cols) in outputs.items()}
    counts={k:len(rows) for k,(rows,cols) in outputs.items()}
    doc=dict(files=files,sizes=counts,overlap=overlap,original_reviews=len(history))
    pin=report('Scheduled.json',doc,create)
    read_schedule(pin)
    print('Scheduled.json',pin,overlap)


def read_schedule(pin):
    receipts=json.loads(verified(HERE/'Scheduled.json',pin))
    def rows(name):
        return table(HERE/name,receipts['files'][name])
    picks={f:{} for f in FEEDS}
    candidates={f:{} for f in FEEDS}
    for d,r,old in zip(SLOTS,rows('Choices.csv'),oldrows('Choices.csv'),strict=True):
        assert old['decision']==r['decision']==iso(d)
        for f in FEEDS:
            assert old[f] in ('',*NAMES) and r[f] in ('',old[f])
            picks[f][d]=r[f]
            candidates[f][d]=old[f]
    rules=sizes()
    guard=iter(rows('Guard.csv'))
    count=0
    expected=((f,d) for f in FEEDS for d in SLOTS)
    for (f,d),rank in zip(expected,rows('Ranks.csv'),strict=True):
        symbol=candidates[f][d]
        if symbol:
            a,b=next(guard),next(guard)
            args=F(a['prior']),F(a['latest']),rules[symbol]
            count+=2
        else:
            args=(None,)*3
        rebuilt,details=evaluate(f,d,symbol,*args)
        assert rank==rebuilt and picks[f][d]==rebuilt['winner']
        if symbol:
            for row,found in zip(details,(a,b),strict=True):
                assert {k:str(money(v)) for k,v in row.items()}==found
    assert next(guard,None) is None and count==receipts['sizes']['Guard.csv']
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


def endpoints():
    f,d,s=FEEDS[0],240,NAMES[0]
    r=dict(tick=F('.0001'),step=F(1),minimum=F(1),maximum=F(2),
           quote_min=F('.1'),quote_max=F(2),min_funds=F('.1'))
    def at(nb,ns,m=0,rule=r):
        return hurdle(rule,F(nb,10010),F(ns,9990),m)
    assert evaluate(f,d,'',None,None,None)==(dict(feed=f,decision=iso(d),candidate='',
                                                base='blank',extra='blank',winner=''),[])
    for m,a,b in [(0,4995,5005),(200,4993,5007)]:
        assert at(a,b,m)['net']==0 and at(a,b,m)['status']=='nonpositive'
        for offset in [-1,1]:
            g=at(a,b+offset,m)
            assert g['net']==offset*F('.0000999')
            assert g['status']==('pass' if offset>0 else 'nonpositive')
        eps=F(1,10**30)
        assert hurdle(r,F(a,10010)+eps,F(b,9990),m)['buy']==F(a+1,10000)
        assert hurdle(r,F(a,10010),F(b,9990)-eps,m)['sell']==F(b-1,10000)
    assert at(4200,5000)['units']==1 and at(4199,5000)['status']=='buy'
    assert at(6193,7000)['units']==1 and at(6193,7000,200)['status']=='buy'
    assert at(5000,5200,rule=dict(r,min_funds=F('.45')))['status']=='buy'
    assert at(5000,5200,rule=dict(r,minimum=F(2)))['status']=='buy'
    for refusal,expected in [(at(6193,1,200),'buy'),(at(5000,999),'sell'),(at(5000,20001),'sell')]:
        assert refusal['status']==expected and all(refusal[k]=='' for k in GUARD[-6:])
    assert at(5000,1000)['status']=='nonpositive'
    for a,b,A,B,accept in [(4995,5006,'pass','nonpositive',False),
                             (6193,7000,'pass','buy',False),
                             (4995,5010,'pass','pass',True)]:
        row,checks=evaluate(f,d,s,F(a,10010),F(b,9990),r)
        assert (row['base'],row['extra'],row['winner'])==(A,B,s if accept else '')
        assert len(checks)==2
    # Fees can change the maximum step without refusing the entire trade.
    rule=dict(r,step=F('.1'),minimum=F('.1'))
    assert at(6193,7000,0,rule)['units']==1 and at(6193,7000,200,rule)['units']==F('.9')
    for a,b in [(None,F(1)),(F(1),None),(F(1),F(0))]:
        try:
            evaluate(f,d,s,a,b,r)
        except Withheld:
            pass
        else:
            raise AssertionError('invalid endpoint')
    prices={coin:{h:F('.50') for h in range(d-168,d)} for coin in NAMES}
    for coin in NAMES[1:5]:
        prices[coin][d-24]=F('.49')
        prices[coin][d-1]=F('.51')
    prices[s][d-24]=F('.51')
    prices[s][d-1]=F('.52')
    rules=dict.fromkeys(NAMES,r)
    sample=extract(f,d,prices,rules)
    assert sample[1]['winner']==s
    for coin in NAMES:
        prices[coin].update({d:F(10),d+1:F(1),d+25:F('.01')})
    prices[s][d-15]=F('.001')
    assert extract(f,d,prices,rules)==sample
    print('Exact break-even, tick and quantity boundaries, stress rejection, fees, missing endpoints and chronology passed')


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
             original=ORIGINAL,fields=[CHOICES,RANKS,GUARD,HOURS,TABLES],fees=[0,200],warmup=168)
    return report('Frozen.json',doc,create)


if __name__=='__main__':
    if not (__debug__ and sys.dont_write_bytecode and sys.flags.isolated and sys.flags.no_site
            and sys.version_info[:2]==(3,12)):
        raise SystemExit('Use Python 3.12 -B -I -S')
    action,*args=sys.argv[1:]
    assert action in ('test','seal','choices','score','verify')
    endpoints()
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
