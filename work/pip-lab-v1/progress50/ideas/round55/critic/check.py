"""PIP-409. Independent choices on completed histories and a separate cash-ledger stage."""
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
PREVIOUS={'round47':'75538133b6b2a8f9986de16a277a78515bcd4b953b930fc5f29aedfbd4334b57',
          'round49':'4aa4aef04e766eba6b3bba31e35e0e84cb64b5c63d6fae4b7c1a9fdd6b1b1af5'}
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


def bits(moves):
    # Sort once, locating the middle pair after dropping the current coin.
    ordered=sorted((v,k) for k,v in moves.items())
    assert len(ordered)==7
    answer={}
    for i,(value,s) in enumerate(ordered):
        left=ordered[2+(i<=2)][0]
        right=ordered[3+(i<=3)][0]
        answer[s]='1' if value*2>left+right else '0'
    return answer


def choose(tapes,d):
    assert set(tapes)==set(NAMES)
    endpoints={}
    for s in NAMES:
        try:
            past=[tapes[s][t] for t in range(d-168,d)]
        except KeyError as exc:
            raise Withheld(d,'missing close '+s) from exc
        if any(x is None or x<=0 for x in past):
            raise Withheld(d,'invalid close '+s)
        endpoints[s]=past[-25::4]
        assert len(endpoints[s])==7
    rising=sum(row[-1]>row[0] for row in endpoints.values())
    cells=dict.fromkeys(NAMES,'')
    for j in range(6):
        moves={s:F(p[j+1]-p[j],p[j]) for s,p in endpoints.items()}
        column=bits(moves)
        for name in NAMES:
            cells[name]+=column[name]
    maximum=max(text.count('1') for text in cells.values())
    ties=[s for s in NAMES if cells[s].count('1')==maximum]
    winner=ties[0] if rising>=4 and len(ties)==1 and maximum>0 else ''
    return dict(rising=rising,**cells,maximum=maximum,ties=len(ties),winner=winner)


def validate_rank(row):
    assert all(len(row[s])==6 and set(row[s])<=set('01') for s in NAMES)
    assert all(sum(int(row[s][i]) for s in NAMES)<=4 for i in range(6))
    scores=[int(row[s],2).bit_count() for s in NAMES]
    high=max(scores)
    count=scores.count(high)
    assert 0<=int(row['rising'])<=7 and (high,count)==(int(row['maximum']),int(row['ties']))
    assert row['winner']==(NAMES[scores.index(high)] if int(row['rising'])>=4 and high and count==1 else '')


def audit_overlap(hours):
    target={(r['feed'],r['symbol'],r['hour']):r for r in hours}
    assert len(target)==len(hours)
    checked=set()
    totals={}
    for label,digest in PREVIOUS.items():
        matches=0
        for previous in table(ROOT/'ideas'/label/'critic/Hours.csv',digest):
            key=previous['feed'],previous['symbol'],previous['hour']
            if key in target:
                assert previous==target[key],key
                matches+=1
                checked.add(key)
        totals[label]=matches
    totals.update(distinct_matches=len(checked),other_required_hours=len(hours)-len(checked))
    return totals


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
    overlap=audit_overlap(hours)
    files={'Choices.csv':export('Choices.csv',list(slots.values()),CHOICES,create),
           'Ranks.csv':export('Ranks.csv',rankings,RANKS,create),
           'Hours.csv':export('Hours.csv',hours,HOURS,create)}
    sizes={'Choices.csv':len(slots),'Ranks.csv':len(rankings),'Hours.csv':len(hours)}
    print('Scheduled.json',report('Scheduled.json',dict(files=files,sizes=sizes,overlap=overlap),create),overlap)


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
    def fixture(changes):
        p={s:{t:F(100) for t in range(d-168,d)} for s in NAMES}
        for name in NAMES:
            for j in range(6):
                h=d-25+4*j
                p[name][h+4]=p[name][h]*(1+F(changes.get(name,[0]*6)[j]))
        return p
    def evaluate(p):
        row=choose(p,d)
        validate_rank(row)
        for name in NAMES:
            expected=''
            for h in range(d-25,d-1,4):
                v=sorted(p[s][h+4]/p[s][h]-1 for s in NAMES if s!=name)
                excess=p[name][h+4]/p[name][h]-1-(v[2]+v[3])/2
                expected+='1' if excess>0 else '0'
            assert expected==row[name]
        return row
    blank=evaluate(fixture({}))
    assert (blank['maximum'],blank['ties'],blank['winner'])==(0,7,'')
    for name in NAMES:
        rest=[k for k in NAMES if k!=name]
        changes={s:[F('.01')]*6 for s in rest}
        changes[name]=[F('-.9'),0,F('.02'),F('.01'),F('.02'),F('.03')]
        p=fixture(changes)
        row=evaluate(p)
        assert row[name]=='001011' and row['winner']==name and row['rising']==6
        assert p[name][d-1]<p[name][d-25]
        p[name][d-24]=F(1)
        p[name][d-26]=F(123)
        p[name][d]=F(1)
        p[name][d+1]=F(999)
        assert evaluate(p)==row
        for h in (d-168,d-27,d-25,d-21,d-1):
            value=p[name].pop(h)
            try:
                choose(p,d)
            except Withheld:
                pass
            else:
                raise AssertionError('Missing close accepted')
            p[name][h]=value
        changes[rest[0]]=changes[name]
        tied=evaluate(fixture(changes))
        assert tied['maximum']==3 and tied['ties']==2 and not tied['winner']
        changes={s:[F('-.1')]*6 for s in rest}
        changes[name]=[F('-.01')]*6
        weak=evaluate(fixture(changes))
        assert weak[name]=='111111' and weak['maximum']==6 and weak['ties']==1 and not weak['winner']
        changes={s:[0]*5+[F('.01') if i<3 else F(0)] for i,s in enumerate(rest)}
        changes[name]=[F('.01')]*6
        assert evaluate(fixture(changes))['winner']==name
        changes[rest[0]]=[0]*6
        assert evaluate(fixture(changes))['winner']==''
        moves=dict(zip(rest,[F(-3),F(-2),F(1),F(3),F(4),F(5)],strict=True))
        for eps,v in ((-1,'0'),(0,'0'),(1,'1')):
            moves[name]=F(2)+F(eps,10**30)
            assert bits(moves)[name]==v
    for i in range(13):
        evaluate(fixture({s:[F((i+3*j+7*k)%11-5,31+j) for k in range(6)] for j,s in enumerate(NAMES)}))
    months=['2025-08','2025-09','2025-10']
    sales=[dict(entry='2025-08-31T23:00Z',exit='2025-09-01T23:00Z',net=F('.08')),
           dict(entry='2025-08-15T01:00Z',exit='2025-08-16T01:00Z',net=F('.10')),
           dict(entry='2025-08-11T01:00Z',exit='2025-08-12T01:00Z',net=F('-.02'))]
    best,rows=remove_month(sales,F('8.16'),months)
    assert best==dict(month='2025-08',removed=F('.08'),no_month=F('8.08')) and rows[2]['sales']==0
    assert remove_month(sales[-1:],F('7.98'),months)[0]==dict(month='',removed=0,no_month=F('7.98'))
    print('Two peer median methods, endpoint order, six-bit ties, declines, breadth, missing history and UTC months passed')


def freeze(plan,create):
    verified(HERE.parent/'Plan.md',plan)
    doc=dict(plan=plan,program=sha256(Path(__file__).read_bytes()).hexdigest(),pricer=CODE,
             pins=lib['PINS'],control=prior['CONTROL'],prior_hours=PREVIOUS,starts=START,end=END,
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
