"""PIP-395. Independent choices on completed histories and a separate cash-ledger stage."""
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
RANKS='feed decision rising BNB BTC ETH SOL TAO XRP ZEC maximum ties winner'.split()
HOURS='feed symbol hour open low close'.split()
TABLES=dict(lib['TABLES'],BestMonth='window feed micro month removed no_month'.split(),
            Months='window feed micro month sales net'.split())
SLOTS=range(START['full'],END,6)
assert len(SLOTS)==1948 and SLOTS[-488:]==range(START['restart'],END,6)
assert NAMES==RANKS[3:10] and list(FEEDS)==CHOICES[1:]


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
    """For each coin construct a mask of hours using only its six peers."""
    assert set(tapes)==set(NAMES)
    rises={}
    falls={}
    rising=0
    for symbol in NAMES:
        try:
            past=[tapes[symbol][t] for t in range(d-168,d)]
        except KeyError as e:
            raise Withheld(d,'missing history '+symbol) from e
        if any(x is None or x<=0 for x in past):
            raise Withheld(d,'invalid history '+symbol)
        prices=past[-25:]
        rising+=int(prices[-1]>prices[0])
        rises[symbol]=sum(1<<i for i in range(24) if prices[i+1]>prices[i])
        falls[symbol]=sum(1<<i for i in range(24) if prices[i+1]<prices[i])
        assert not (rises[symbol]&falls[symbol])
    cells={}
    scores={}
    for symbol in NAMES:
        peers=tuple(falls[name] for name in NAMES if name!=symbol)
        assert len(peers)==6
        weak=sum(1<<i for i in range(24) if sum((mask>>i)&1 for mask in peers)>=4)
        w=weak.bit_count()
        a=(weak&rises[symbol]).bit_count()
        b=rises[symbol].bit_count()-a
        assert 0<=a<=w and 0<=b<=24-w
        cells[symbol]=f'{w}/{a}/{b}'
        if 0<w<24:
            scores[symbol]=F(24*a-w*(a+b),w*(24-w))
    maximum=max(scores.values(),default=None)
    leaders=[s for s in scores if scores[s]==maximum]
    winner=leaders[0] if rising>=4 and len(leaders)==1 and maximum>0 else ''
    text='' if maximum is None else f'{maximum.numerator}/{maximum.denominator}'
    return dict(rising=rising,**cells,maximum=text,ties=len(leaders),winner=winner)


def validate_rank(r):
    """Reconstruct the decision from its diagnostic counts using two fractions."""
    assert 0<=int(r['rising'])<=7
    scores={}
    for s in NAMES:
        w,a,b=map(int,r[s].split('/'))
        assert 0<=w<=24 and 0<=a<=w and 0<=b<=24-w
        if w and w<24:
            scores[s]=F(a,w)-F(b,24-w)
    if not scores:
        assert (r['maximum'],int(r['ties']),r['winner'])==('',0,'')
        return
    high=max(scores.values())
    winners=[s for s,v in scores.items() if v==high]
    assert r['maximum']==f'{high.numerator}/{high.denominator}' and int(r['ties'])==len(winners)
    assert r['winner']==(winners[0] if int(r['rising'])>=4 and high>0 and len(winners)==1 else '')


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
            validate_rank(result)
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
        validate_rank(r)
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
    def evaluate(tapes):
        result=choose(tapes,d)
        validate_rank(result)
        return result
    def make(changes):
        p=flat()
        for s in NAMES:
            for h in range(d-24,d):
                p[s][h]=p[s][h-1]+changes.get(h,{}).get(s,0)
        return p
    p=flat()
    result=evaluate(p)
    assert result['maximum']==result['winner']=='' and result['ties']==0
    assert all(result[s]=='0/0/0' for s in NAMES)
    p=make({h:dict.fromkeys(NAMES,-1) for h in range(d-24,d)})
    result=evaluate(p)
    assert result['maximum']==result['winner']=='' and result['ties']==0
    assert all(result[s]=='24/0/0' for s in NAMES)
    for candidate in NAMES:
        others=[s for s in NAMES if s!=candidate]
        falls=dict.fromkeys(others[:4],-1)
        latest=dict.fromkeys(others[:4],2)
        # The four falling names see only three falling peers. All other
        # names see four. One rising candidate can still fall on the day.
        change={d-24:dict(falls,**{candidate:1}),d-1:dict(latest,**{candidate:-2})}
        p=make(change)
        result=evaluate(p)
        assert result[candidate]=='1/1/0' and result['rising']==4
        assert (result['maximum'],result['ties'],result['winner'])==('1/1',1,candidate)
        assert all(result[s]=='0/0/1' for s in others[:4])
        assert all(result[s]=='1/0/0' for s in others[4:])
        p[others[0]][d-1]=F(100)
        assert evaluate(p)==dict(result,rising=3,winner='')
        p[others[0]][d-1]=F(100)+F(1,10**30)
        p[candidate][d-26]=F(1)
        p[candidate][d]=F(100000)
        p[candidate][d+1]=F(1)
        assert evaluate(p)==result
        change[d-24][others[4]]=1
        tie=evaluate(make(change))
        assert (tie['maximum'],tie['ties'],tie['winner'])==('1/1',2,'')
        del change[d-24][others[4]]
        change[d-24][candidate]=0
        zero=evaluate(make(change))
        assert (zero['maximum'],zero['ties'],zero['winner'])==('0/1',3,'')
        change[d-24][candidate]=-1
        result=evaluate(make(change))
        assert all(result[s].startswith('1/') for s in NAMES)
        # The last transition and two distinct denominators both matter.
        p=make({d-24:falls,d-16:dict(latest,**{candidate:1}),
                d-10:dict(latest,**{candidate:1}),d-1:dict(falls,**{candidate:1})})
        result=evaluate(p)
        assert result[candidate]=='2/1/2' and result['maximum']=='9/22' and result['winner']==candidate
        for h in (d-168,d-25,d-1):
            old=p[candidate].pop(h)
            try:
                choose(p,d)
            except Withheld:
                pass
            else:
                raise AssertionError('Missing close was accepted')
            p[candidate][h]=old
    p=make({d-24:dict.fromkeys(NAMES,-1),d-1:dict.fromkeys(NAMES,2)})
    negative=evaluate(p)
    assert negative['maximum']=='-1/23' and negative['ties']==7 and not negative['winner']
    for h in range(d-168,d):
        for i,s in enumerate(NAMES):
            p[s][h]=F(100+((i+2)*h*h+13*i*h)%29,7+i)
    result=evaluate(p)
    for s in NAMES:
        groups=[[],[]]
        for t in range(d-24,d):
            weak=sum(p[k][t-1]>p[k][t] for k in NAMES if k!=s)>=4
            groups[int(weak)].append(int(p[s][t]>p[s][t-1]))
        assert result[s]==f'{len(groups[1])}/{sum(groups[1])}/{sum(groups[0])}'
    calendar=['2025-08','2025-09','2025-10']
    sales=[dict(entry='2025-08-31T23:00Z',exit='2025-09-01T23:00Z',net=F('.08')),
           dict(entry='2025-08-15T01:00Z',exit='2025-08-16T01:00Z',net=F('.10')),
           dict(entry='2025-08-11T01:00Z',exit='2025-08-12T01:00Z',net=F('-.02'))]
    best,rows=remove_month(sales,F('8.16'),calendar)
    assert best==dict(month='2025-08',removed=F('.08'),no_month=F('8.08')) and rows[2]['sales']==0
    assert remove_month(sales[-1:],F('7.98'),calendar)[0]==dict(month='',removed=0,no_month=F('7.98'))
    print('Peer exclusion, 0/24, signs, fractions, breadth, ties, cutoff, gaps and UTC month checks passed.')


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
