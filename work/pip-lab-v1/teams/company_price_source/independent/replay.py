"""PIP-297 independent archive and annual capital check. No downloads."""
from decimal import Decimal as D, getcontext
from pathlib import Path
import sys, io, csv, hashlib, json, math, re, itertools
getcontext().prec = 40
H = Path(__file__).resolve().parent
T = H.parents[1]
L = T.parent
ORIG = T / 'company_only/results'
P = L / 'multi_asset/Daily.parquet'
CHARGES = {'standard':D('0.0005'), 'stress':D('0.002')}
USED = {}
ZERO = D('0')
def must(v, msg):
    if not v: raise ValueError(msg)
def hashof(p):
    must(p.resolve() == p and p.is_relative_to(L), 'path')
    return hashlib.sha256(p.read_bytes()).hexdigest()
def use(p, expected=None):
    h = hashof(p)
    must(not expected or h == expected, 'pin '+p.name)
    USED[p.relative_to(L).as_posix()]=h
    return p
def emit(file, obj):
    if isinstance(obj,list):
        out=io.StringIO()
        w=csv.DictWriter(out,fieldnames=list(obj[0]),lineterminator='\n')
        w.writeheader()
        w.writerows(obj)
        raw=out.getvalue().encode('ascii')
    else:
        raw=(json.dumps(obj,default=str,indent=2,sort_keys=True,allow_nan=False)+'\n').encode('ascii')
    dst=H/file
    must(dst.resolve()==dst and dst.parent==H,'write path')
    if not dst.exists():
        with dst.open('xb') as s: s.write(raw)
    must(dst.read_bytes()==raw,'replay changed '+file)
    return hashof(dst)

def read():
    must(sys.version_info[:2]==(3,12),'interpreter')
    use(P,'89b199d86a3542607534db22eb39b094eb425f848598274cbc214463e7ec4b3b')
    use(H/'Plan.md','2c9dc196bf6f5b21c9498791ae017d1e8779d72b276fdd11d34a743a6151aea0')
    use(H/'replay.py')
    use(T/'company_only/Plan.md','170ad2f7b69dfd5d30fda590c271bd808c3e71e01c7e6595fb95706f0fc30d20')
    use(T/'daily_verifier/reader.py','6d1d4845c12c5fbe0c83677993796829f4086f75b2ed770456f7a0b86fb4cd4f')
    roster_file=use(T/'historical_membership/coverage.py','f8302d582cdc273e15bb65c6d064be4c5bf16688faa0eab67c2d64546e1b4193')
    stock=re.search(r'COMPANIES = """([A-Z -]+)"""',roster_file.read_text()).group(1).split()
    must(len(set(stock))==len(stock)==128,'roster')
    sys.path.insert(0,str(T/'daily_verifier'))
    import reader
    must(reader.pa.__version__=='20.0.0','PyArrow')
    arch=reader.parquet.ParquetFile(str(P))
    dat=arch.read(columns=['Date']+stock,use_threads=False)
    dates=list(map(str,reader.days()))
    legal=set(dates)
    table={}
    extra=[]
    for row in dat.to_pylist():
        dt=str(reader.parse_date(row.pop('Date')))
        if dt < dates[0] or dt>dates[-1]: continue
        must(dt not in table, 'duplicate date')
        if dt not in legal:
            must(all(v is None or math.isnan(v) for v in row.values()),'unexpected trading day')
            extra.append(dt)
        else:
            table[dt]={s:D(str(v)) for s,v in row.items() if v is not None and v>0 and math.isfinite(v)}
    must(list(table)==dates and len(dates)==2902 and extra==['2026-05-25'],'calendar')
    return stock,{d:v for d,v in table.items() if d<'2026-07-01'}

def loadreported():
    f=use(ORIG/'Evidence.json','542f8be59dab6db9fcc29ec979dc4a08697370fbb7e47897f0cc1b6a8e9904a9')
    pins=json.loads(f.read_bytes())['csv_sha256']
    pins.update(Challenge='e8cf253845b653a8f5febed430a45bd823606f514d8cf4d1890f476695a1a326',
                ChallengeMonths='ddf1238e2cf3ae4b5fe4b7d97562f1e86a404b7cc5f9768d3ca10c0977cb1642',
                ChallengeLots='d86f57a60551ef6bfcfb8d009f0c167f61b16d2cb4550deb7986b516ad50f05e')
    data={}
    for k in ['Signals','Accounts','Months','Holdings','Challenge','ChallengeMonths','ChallengeLots']:
        f=use(ORIG/(k+'.csv'),pins[k])
        with f.open(encoding='ascii',newline='') as h:
            data[k]=[r for r in csv.DictReader(h) if r.get('strategy','drift')=='drift' and r.get('group','all')=='all']
    return data

def rank(history, universe, days):
    eligible=[s for s in universe if all(s in history[d] for d in days)]
    return sorted(eligible,key=lambda s:(-history[days[-1]][s]/history[days[0]][s],s))

def qualify(stock, table, reported):
    byyear={str(y):[d for d in table if d[:4]==str(y)] for y in range(2014,2027)}
    rows=[]; slots={}; big={}; scanned=set(); unavailable=0
    for i in range(2016,2027):
        year=str(i); window=[byyear[str(i-2)][-1]]+byyear[str(i-1)]
        picks=rank(table,stock,window)
        slots[year]=picks[:5]
        prev=next(r for r in reported if r['year']==year)
        must(prev['top'].split('+')==picks[:5] and len(picks)==int(prev['eligible']) and
             len(window)==int(prev['sessions']) and window[0]==prev['begin'] and
             window[-1]==prev['signal'] and byyear[year][0]==prev['effective'],'year signal')
        unavailable+=len(stock)-len(picks)
        tail=byyear[year]; following=byyear.get(str(i+1),[None])[0]
        for rk,s in enumerate(picks[:5],start=1):
            def ret(a,b):
                return table[b][s]/table[a][s]-1
            must(all(s in table[d] for d in tail),'unpriced selected holding')
            rows.append(dict(year=year,rank=rk,ticker=s,eligible=len(picks),signal_from=window[0],
                signal_to=window[-1],prior=ret(window[0],window[-1]),sixth=picks[5],
                sixth_return=table[window[-1]][picks[5]]/table[window[0]][picks[5]]-1,
                day1=tail[0],day4=tail[3],end=tail[-1],forward=ret(window[-1],tail[-1]),
                day1_to_day4=ret(tail[0],tail[3]),day1_to_end=ret(tail[0],tail[-1]),
                day4_to_end=ret(tail[3],tail[-1]),next_reset=following or '',
                day1_to_next=ret(tail[0],following) if following else '',
                day4_to_next=ret(tail[3],following) if following else ''))
            for d1,d2 in itertools.pairwise(window+tail):
                if (d2,s) in scanned:continue
                scanned.add((d2,s))
                r=ret(d1,d2)
                if abs(r)>=D('0.25'): big[d2,s]=dict(date=d2,ticker=s,change=r)
    must(len(rows)==55 and len(slots)==11 and len(reported)==11,'slots')
    altered=dict(table)
    altered['2025-06-30']=table['2025-06-30'].copy()
    del altered['2025-06-30'][slots['2026'][0]]
    must(slots['2026'][0] not in rank(altered,stock,window),'gapped prior still eligible')
    return rows,slots,dict(unavailable_label_years=unavailable, unique_daily_changes=len(scanned),
                            moves_ge_25pct=[big[k] for k in sorted(big)],prior_gap_excluded=slots['2026'][0])

def portfolio(table,months,slots,start,n,rate,delayed=False,omit=None):
    # Dollar values at the latest mark. Every re-mark applies a ratio only to held dollars.
    mnames=list(months)
    j=mnames.index(start)
    cur=months[mnames[j-1]][-1]
    cash=D(40000); held={}; book={}; trace={}; fees=ZERO; sales=buys=closed=0
    def mark(date):
        nonlocal cur
        for s in held:
            held[s]*=table[date][s]/table[cur][s]
        cur=date
    def sale(s,fraction):
        nonlocal cash,fees,sales,closed
        value=held[s]*fraction
        charge=1+value*rate
        fees+=charge
        sales+=1
        cash+=value-charge
        if fraction==1:
            closed+=1
            del held[s]
        else:held[s]-=value
    for m in mnames[j:j+n]:
        days=months[m]
        if m==start or m.endswith('-01'):
            year=m[:4]
            bucket=[s for s in slots[year] if (year,s)!=omit]
            desired=(cash+sum(held.values()))/5
            reduce={}
            for s,v in held.items():
                if s not in bucket:reduce[s]=D(1)
                elif v-desired>=25:reduce[s]=(v-desired)/v
            if reduce:
                mark(days[0])
                for s,x in reduce.items():sale(s,x)
                mark(days[2])
            target=(cash+sum(held.values()))/5
            needs={s:target-held.get(s,ZERO) for s in bucket if target-held.get(s,ZERO)>=25}
            fraction=max(ZERO,min(D(1),(cash-len(needs))/((1+rate)*sum(needs.values())))) if needs else ZERO
            entry=days[3] if reduce or (delayed and m==start) else days[0]
            mark(entry)
            if m=='2026-01':
                must(not held,'overlap unexpected in January 2026')
                trace=dict(baseline=book.get('2025-12',D(40000)),after_old_sales=cash,entry=entry,legs={})
            if fraction:
                for s,q in needs.items():
                    value=q*fraction
                    charge=1+value*rate
                    buys+=1
                    fees+=charge
                    held[s]=held.get(s,ZERO)+value
                    cash-=value+charge
                    if m=='2026-01':
                        trace['legs'][s]={'spent':value+charge,'fees':charge}
            must(cash>=D('-1e-20'),'overdrawn')
        # Test intermediate price availability even without an order.
        for d in days:
            if d>=cur: mark(d)
        book[m]=cash+sum(v*(1-rate)-1 for v in held.values())
    for s in list(held):
        if trace:
            leg=trace['legs'][s]
            leg['terminal_after_rate']=held[s]*(1-rate)
            leg['received']=leg['terminal_after_rate']-1
            leg['fees']+=1+held[s]*rate
            leg['net']=leg['received']-leg['spent']
        sale(s,D(1))
    must(abs(cash-book[m])<D('1e-20'),'double charge')
    if trace:
        trace['old_exit_movement']=trace['after_old_sales']-trace['baseline']
        trace['new_net']=sum(t['net'] for t in trace['legs'].values())
        trace['end']=cash
        must(abs(trace['after_old_sales']+trace['new_net']-cash)<D('1e-20'),'profit accounting')
    return dict(cash=cash,fees=fees,sales=sales,buys=buys,closures=closed,months=book,trace=trace)

def check(stock,table,reported):
    rows,slots,meta=qualify(stock,table,reported['Signals'])
    months={m:list(g) for m,g in itertools.groupby(table,key=lambda d:d[:7])}
    altered={**table,'2026-04-01':table['2026-04-01'].copy()}
    del altered['2026-04-01']['MU']
    try:portfolio(altered,months,slots,'2026-01',6,CHARGES['standard'])
    except KeyError as e:must(e.args[0]=='MU','unexpected gap')
    else:raise ValueError('unpriced held stock tolerated')
    meta['held_gap_rejected']=True
    trace={}; diffs=[]; counts={}; links=0
    def match(a,b):
        diffs.append(abs(D(a)-D(b)))
        must(diffs[-1] < D('0.00001'),'dollar mismatch '+str(diffs[-1]))
    for label,rate in CHARGES.items():
        accounts=[r for r in reported['Accounts'] if r['cost']==label]
        must(len(accounts)==230,'account counts')
        hits={12:[],16:[]}; tests={12:0,16:0}; t={}
        for r in accounts:
            s=r['start']; n=int(r['months'])
            calc=portfolio(table,months,slots,s,n,rate)
            for k in ['cash','fees']:match(calc[k],r[k])
            for k in ['buys','sales','closures']:must(calc[k]==int(r[k]),'count '+k)
            if n in hits:
                tests[n]+=1
                if calc['cash']>=D(40000+n*4000):hits[n].append(s)
            if n==126 or (s,n)==('2025-03',16):
                f='Months' if n==126 else 'ChallengeMonths'
                prev=[p for p in reported[f] if p['cost']==label and p.get('start',s)==s]
                must(len(prev)==n,'month count')
                for p in prev:match(calc['months'][p['month']],p['closing'])
                f='Holdings' if n==126 else 'ChallengeLots'
                prev=[p for p in reported[f] if p['cost']==label and p.get('start',s)==s and p['entered'][:4]=='2026']
                must(len(prev)==5,'holding count')
                for p in prev:
                    must(p['entered']==calc['trace']['entry'] and p['exited']=='2026-06-30','holding dates')
                    for k in ['spent','received','fees','net']:
                        match(calc['trace']['legs'][p['ticker']][k],p[k])
                links+=len(prev)
            if n in (6,126) or (s,n)==('2025-03',16):t[s]=calc['trace']
        must(tests=={12:115,16:111},'test windows')
        t['delay_only']=portfolio(table,months,slots,'2026-01',6,rate,True)['trace']
        small=portfolio(table,months,slots,'2025-03',16,rate)
        target=t['2025-03']; margin=target['end']-D(104000)
        stresses={}
        for names in (['MU'],['INTC'],['MU','INTC'],sorted(target['legs'])):
            exposure=sum(target['legs'][s]['terminal_after_rate'] for s in names)
            stresses['+'.join(names)]=margin/exposure
        # Re-run with only the terminal observation reduced for the two chips.
        adjusted={**table,'2026-06-30':table['2026-06-30'].copy()}
        for s in ('MU','INTC'):
            adjusted['2026-06-30'][s]*=1-stresses['MU+INTC']
        match(portfolio(adjusted,months,slots,'2025-03',16,rate)['cash'],104000)
        omit_cases={}
        for r in reported['Challenge']:
            if r['start']=='2025-03' and r['cost']==label and r['removed'].startswith('2026:'):
                s=r['removed'].split(':')[1]
                calc=portfolio(table,months,slots,'2025-03',16,rate,omit=('2026',s))
                match(calc['cash'],r['cash'])
                omit_cases[s]=calc['cash']
        must(len(omit_cases)==5,'omissions')
        counts[label]=dict(accounts=len(accounts),windows=tests,hits=hits)
        trace[label]=dict(bridges=t, surplus=margin, reduction_to_target=stresses,
                         omitted_2026=omit_cases, march2026=small['months']['2026-03'])
    meta.update(robust_checks=counts,dollar_comparisons=len(diffs),largest_error=max(diffs),matched_2026_legs=links)
    return rows,trace,meta

def run(lock=False):
    if lock:
        read()
        loadreported()
        print(emit('Frozen.json',dict(inputs=USED)))
        return
    before=hashof(H/'Frozen.json')
    stock,table=read()
    reported=loadreported()
    must(json.loads((H/'Frozen.json').read_bytes())['inputs']==USED,'frozen content')
    rows,bridges,meta=check(stock,table,reported)
    meta.update(seal=before,sha256={'Slots.csv':emit('Slots.csv',rows),'Bridges.json':emit('Bridges.json',bridges)})
    print(emit('Check.json',meta))
if __name__=='__main__':run(sys.argv[1:]==['freeze'])
