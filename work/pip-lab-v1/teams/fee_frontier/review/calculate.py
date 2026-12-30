"""Freeze independent formulas and scenarios before running the critic."""
from independent import *
from synthetic import checks
from io import StringIO
import datetime as dt

PIN='d2408134379bc02b05fdd7f921990316a70b6e7f2285600f4b853bb451cd3414'
INPUTS=['independent.py','synthetic.py','calculate.py']
FILES=LAB/'teams/extension_transfer/results'
RATES=list(itertools.product((0,5,10,20,50),(0,310,1000,3100,6200),(0,)))+[(20,3100,15)]
SETUP={'existing':0,'new':TARGET_COST}

def dump(value):
    return (json.dumps(value,sort_keys=True,indent=2,allow_nan=False)+'\n').encode('ascii')

def publish(name,data,write):
    path=HERE/name
    if write:
        must(path.resolve()==path and path.parent==HERE,'writer path')
        with path.open('xb') as out: out.write(data)
    b=hashlib.sha256(data).hexdigest()
    eq(hash_file(path),b,name)
    return b

def lock():
    eq(sys.version_info[:2],(3,12),'Python')
    eq(hash_file(ROOT/'Plan.json'),PIN,'cost freeze')
    design=json.loads((ROOT/'Plan.json').read_bytes())['sealed']
    eq(hash_file(ROOT/'Protocol.md'),design['protocol'],'plan')
    eq(design['rates'],[list(t) for t in RATES],'rates')
    eq(design['setup'],SETUP,'account assumptions')
    eq(design['rosters'],{k:list(v) for k,v in PAIRS.items()},'groups')
    for name,h in design['sources'].items():
        eq(hash_file(LAB/name),h,'prior source')
    for name,meta in design['prior'].items():
        eq(hash_file(FILES/name),meta['sha256'],'PIP-48 results')
    verify_inputs()
    return dict(design=PIN,programs={n:hash_file(HERE/n) for n in INPUTS},synthetic=checks(),
                python=sys.version.split()[0],purpose='historical cost sensitivity only',eligible_for_execution=False)

def save_lock():
    stamp=lock()
    stamp['utc']=dt.datetime.now(UTC).isoformat()
    print(publish('Freeze.json',dump(stamp),True))

def digest_check():
    sealed=json.loads((HERE/'Freeze.json').read_bytes())
    stamp=lock()
    stamp['utc']=sealed['utc']
    eq(stamp,sealed,'frozen critic')
    return hash_file(HERE/'Freeze.json')

def references():
    with (FILES/'cases.csv').open(encoding='ascii',newline='') as f:
        key=lambda r:(r['group'],r['window'],r['scenario'],r['omitted'])
        rows={key(r):r for r in csv.DictReader(f) if r['rule']=='renew'}
    eq(len(rows),192,'prior renewal count')
    digests={k:hashlib.sha256() for k in rows}
    with (FILES/'trades.csv').open(encoding='ascii',newline='') as f:
        for r in csv.DictReader(f):
            if r['rule']!='renew':continue
            line=','.join(r[k] for k in ('symbol','entry','exit','stake','net','cash'))+'\n'
            digests[key(r)].update(line.encode('ascii'))
            CHECKS['original_sale_rows']+=1
    for k,v in digests.items(): rows[k]['digest']=v.hexdigest()
    with (FILES/'passive.csv').open(encoding='ascii',newline='') as f:
        passive_net={(r['group'],r['window'],r['scenario'],r['reference']):int(r['net']) if r['net'] else None for r in csv.DictReader(f)}
    eq(len(passive_net),48,'prior passive count')
    return rows,passive_net

def prior_check(cases,passives,key,stats,btc,hold):
    row=cases[key]
    for k in 'sales extensions stops too_small missed_entry cash draw raw paid received net without_month without_asset without_sale wins'.split():
        eq(stats[k],int(row[k]) if row[k] else None,(key,k))
    eq(stats['fees'],int(row['friction']),'prior fees')
    eq(stats['digest'],row['digest'],(key,'old ledger'))
    CHECKS['original_accounts']+=1
    if not key[-1]:
        eq(btc,passives[key[:3]+('btc',)],(key,'old BTC'))
        eq(hold,passives[key[:3]+('first',)],(key,'old first'))
        CHECKS['original_passives']+=2

def benchmark(tapes,stats,begin,end,bp,fee,haircut,lock):
    btc=passive(tapes['BTCUSDT'][0],begin+1,end,bp,fee,haircut,lock)
    symbol,entry=stats['first'] or ('',None)
    hold=passive(tapes[symbol][0],entry,end,bp,fee,haircut,lock) if symbol else None
    return btc,hold

def one_case(tapes,method,group,window,name,bp,flat,sale_bp,omit,refs):
    begin,end=WINDOWS[window]
    upfront=SETUP[name]
    discount=.9985 if sale_bp else 1.
    value,events=account(tapes,*method,bp,flat,discount,upfront)
    btc,hold=benchmark(tapes,value,begin,end,bp,flat,discount,upfront)
    original={(20,3100,0):'standard',(10,310,0):'lower',(50,6200,0):'stress',(20,3100,15):'sale15'}
    old=original.get((bp,flat,sale_bp))
    if not upfront and old:
        prior_check(*refs,(group,window,old,omit),value,btc,hold)
    CHECKS['all_accounts']+=1
    CHECKS['all_sale_rows']+=value['sales']
    CHECKS['all_unpriced']+=int(value['net'] is None)
    CHECKS['unpriced_passive_first']+=int(hold is None)
    CHECKS['unpriced_btc']+=int(btc is None)
    CHECKS['reduced_tickets']+=value['shrunk']
    CHECKS['reduced_paths']+=int(value['shrunk']>0)
    if omit:must(all(e[0]!=omit for e in events),'omitted asset purchased')
    return dict(group=group,window=window,setup=name,bp=bp,flat=flat,sale_bp=sale_bp,omitted=omit,
          **{k:value[k] for k in 'sales extensions stops too_small missed_entry raw deposit net cash draw without_sale without_month without_asset'.split()},
          friction=value['fees'],trade_net=value['raw']-value['fees'],first_symbol=(value['first'] or ('',))[0],
          hold_first=hold,hold_btc=btc,minimum_stake=value['min_stake'],reduced=value['shrunk'],sale_digest=value['digest'],
          best_asset=value['asset_name'],best_month=value['month_name'],most_profitable_exit=format_time(value['sale_name']) if value['sale_name'] else None)

def thresholds(tapes,method,window,setup,bp):
    """Split on the first charge with a different funded record, via bisection of identical prefixes."""
    a,b=WINDOWS[window]
    charge=SETUP[setup]
    @cache
    def actual(flat):
        v,events=account(tapes,*method,bp,flat,1.,charge)
        btc,hold=benchmark(tapes,v,a,b,bp,flat,1.,charge)
        must(v['net'] is not None and btc is not None and hold is not None,'incomplete frontier')
        movements=tuple(e[:4] for e in events)
        margins=(v['net'],v['net']-btc,v['net']-hold,v['net']-max(btc,hold,0))
        return movements,margins
    labels=('cash','btc','first','all')
    curves={k:[] for k in labels}
    first=0
    runs=[]
    probes=set()
    while first<=3100:
        initial,margins=actual(first)
        low,high=first,3101
        while high-low>1:
            trial=(low+high)//2
            if actual(trial)[0]==initial: low=trial
            else: high=trial
        eq(actual(low)[0],initial,'same admission prefix')
        if high<=3100: must(actual(high)[0]!=initial,'unexpected adjacent prefix')
        n=len(initial)
        runs.append(dict(lo=first,hi=low,sales=n,net_lo=margins[0],net_hi=actual(low)[1][0]))
        probes.update((first,low))
        for fee in range(first,low+1):
            diff=2*(fee-first)
            cash=margins[0]-n*diff
            btc=margins[1]-(n-1)*diff
            hold=margins[2]-(n-1)*diff
            for k,x in zip(labels,(cash,btc,hold,min(cash,btc,hold))):
                curves[k].append(x)
        first=high
    out={}
    for k,values in curves.items():
        eq(len(values),3101,'whole fixed domain')
        spans=[]
        for t,x in enumerate(values):
            if x<=0:continue
            if spans and spans[-1][1]+1==t: spans[-1][1]=t
            else: spans.append([t,t])
        ties=[t for t,x in enumerate(values) if x==0]
        for lower,upper in spans:
            probes.update([lower-1,lower,upper,upper+1])
        probes.update(ties)
        out[k]=dict(positive=spans,equal=ties)
    for t in sorted(probes):
        if 0<=t<=3100:
            eq(actual(t)[1],tuple(curves[k][t] for k in labels),'fee crossing')
            CHECKS['endpoint_checks']+=1
    CHECKS['interval_replays']+=actual.cache_info().misses
    CHECKS['unchanged_path_intervals']+=len(runs)
    actual.cache_clear()
    return dict(window=window,setup=setup,bp=bp,segments=runs,margins=out)

def report(cases):
    keyed={(r['group'],r['window'],r['setup'],r['bp'],r['flat'],r['sale_bp'],r['omitted']):r for r in cases}
    eq(len(keyed),2496,'unique cases')
    details=[]
    for group in PAIRS:
        for setup in SETUP:
            priced=[]
            for bp,fee,extra in RATES:
                row=keyed[group,'full',setup,bp,fee,extra,'']
                if bp and fee and row['net'] is not None:
                    priced.append((-row['net'],bp,fee,extra))
            best=min(priced)[1:]
            for rate in RATES:
                results=[]
                for window in WINDOWS:
                    r=keyed[(group,window,setup,*rate,'')]
                    omissions={s:keyed[(group,window,setup,*rate,s)]['net'] for s in PAIRS[group]}
                    priced=[x for x in omissions.values() if x is not None]
                    n=r['net']
                    controls=[0,r['hold_btc'],r['hold_first']]
                    beats_all=n is not None and None not in controls and n>max(controls)
                    resilience=all(r[f'without_{k}'] is not None and r[f'without_{k}']>0 for k in ('sale','asset','month'))
                    complete=len(priced)==7 and min(priced)>0
                    supported=beats_all and resilience and complete and (window!='full' or r['sales']>=100)
                    results.append(dict(case=r,omissions=omissions,above_controls=beats_all,positive_removals=resilience,
                             positive_reranks=complete,qualifies_sensitivity=supported))
                CHECKS['joint_cases']+=1
                CHECKS['all_pass']=CHECKS['all_pass']+int(all(x['qualifies_sensitivity'] for x in results))
                CHECKS['both_halves_positive']+=int(all(x['case']['net'] is not None and x['case']['net']>0 for x in results[1:]))
                CHECKS['full_positive']+=int(results[0]['case']['net'] is not None and results[0]['case']['net']>0)
                CHECKS['beats_controls_all_windows']+=int(all(x['above_controls'] for x in results))
                if rate in (best,(10,310,0),(0,0,0),(20,3100,0)):
                    details.append(dict(group=group,setup=setup,rate=list(rate),strongest_nonzero=rate==best,windows=results))
    return details

def run(record):
    stamp=digest_check()
    tapes=load_tapes()
    refs=references()
    cases=[]
    bounds=[]
    for group,members in PAIRS.items():
        rank=ranking(tapes,members)
        for window,(a,b) in WINDOWS.items():
            for omit in ('',*members):
                method=from_grid(tapes,*rank,a,b,omit)
                for setup in SETUP:
                    for rate in RATES:
                        cases.append(one_case(tapes,method,group,window,setup,*rate,omit,refs))
                    if group=='next' and not omit:
                        for bp in (0,5,10,20):
                            bounds.append(thresholds(tapes,method,window,setup,bp))
                method[1].cache_clear()
    eq(len(bounds),24,'boundary cases')
    eq(CHECKS['original_accounts'],192,'PIP-48 renewals')
    eq(CHECKS['original_passives'],48,'matched holds')
    details=report(cases)
    data=StringIO()
    writer=csv.DictWriter(data,fieldnames=list(cases[0]),lineterminator='\n')
    writer.writeheader()
    writer.writerows(cases)
    digest_check()
    manifest={'Cases.csv':publish('Cases.csv',data.getvalue().encode('ascii'),record),
              'Intervals.json':publish('Intervals.json',dump(bounds),record),
              'Highlights.json':publish('Highlights.json',dump(details),record)}
    receipt=dict(freeze=stamp,inputs=PINS,totals=dict(CHECKS),files=manifest,eligible_for_execution=False)
    print(publish('Independent.json',dump(receipt),record))
    print(json.dumps(receipt,indent=2))
    for r in details:
        if r['strongest_nonzero']:
            print(r['group'],r['setup'],r['rate'],[w['case']['net'] for w in r['windows']])
    for r in bounds:
        if r['window']=='full':print(r['setup'],r['bp'],r['margins']['cash'],r['margins']['all'])

if __name__=='__main__':
    if sys.argv[1:]==['freeze']: save_lock()
    elif sys.argv[1:] in (['score'],['verify']):run(sys.argv[1]=='score')
    else:raise ValueError('use freeze, score or verify')

