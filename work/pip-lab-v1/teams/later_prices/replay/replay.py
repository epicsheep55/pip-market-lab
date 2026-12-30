"""PIP-200 independent Adaptive mix reconstruction. Isolated Python 3.12 only."""
from collections import Counter
from datetime import UTC,datetime
from statistics import fmean
from pathlib import Path
from math import sqrt,floor,isfinite
from struct import Struct
import calendar,csv,io,hashlib,json,sys,zipfile

HERE=Path(__file__).resolve().parent
LAB=HERE.parents[2]
PINS={
 'protocol.json':'a1ed250bf9ae3ce270870e59d30ecaf287f8a3b28f6d36cca18d6c4c0858d0e0',
 'run01/receipt.json':'d5e7d8f6793c9f71eac59b0130fbcf4d0d7358e586eba313e6b80024fac3e26e',
 'teams/scale_question/Receipt.json':'d6e4f9b73dc679c9d219d1abbae5a21798ef2b0f8f03d0369e8891198359ff53'}
SYMS=('BNBUSDT','BTCUSDT','ETHUSDT','SOLUSDT','TAOUSDT','XRPUSDT','ZECUSDT')
CASES={'small':(8_000_000,620_000,820_000),
       'scaled':(40_000_000_000,3_100_000_000,4_100_000_000)}
RATES={'lower':(1000,310),'standard':(2000,3100),'higher':(5000,6200)}
H=3600
BAR=Struct('<7d')
def require(ok,msg):
    if not ok: raise ValueError(msg)
def sha(raw):
    return hashlib.sha256(raw).hexdigest()
def exact(relative,expected):
    content=(LAB/relative).read_bytes()
    require(sha(content)==expected,'file differs '+relative)
    return content
def stamp(month):
    return int(datetime.fromisoformat(month+'-01T00:00:00+00:00').timestamp())
def month(timestamp):
    return datetime.fromtimestamp(timestamp,UTC).strftime('%Y-%m')
def months(a,b):
    return sorted({month(i) for i in range(a,b,24*H)})
def snapshot(name,record):
    p=HERE/name
    if not p.exists():
        with p.open('x',encoding='ascii',newline='\n') as fp:
            json.dump(record,fp,sort_keys=True,separators=(',',':'),allow_nan=False)
            fp.write('\n')
    require(json.loads(p.read_bytes())==record,'receipt mismatch '+name)
    return sha(p.read_bytes())
def seal(name,data,create=False):
    p=HERE/name
    if create and not p.exists():
        snapshot(name,dict(utc=datetime.now(UTC).isoformat(),sealed=data))
    require(json.loads(p.read_bytes())['sealed']==data,'seal mismatch '+name)
    return sha(p.read_bytes())
def manifest():
    original,arm,priced=[json.loads(exact(p,h)) for p,h in PINS.items()]
    require(original['data']['hours'][10]==24 and arm['plan']==PINS['protocol.json'],'original plan')
    for key in ('tape.py','sim.py','rules.py'):
        exact('engine/'+key,original['data']['rules'][key])
    return original['data']['sources']['majors'],next(r['sha'] for r in arm['records'] if r['worker']==11),priced['sha256']

def measures(history):
    """Analyze precisely 168 completed hours, ending at D-1, independent of feature archive."""
    require(len(history)==168,'history length')
    if any(bar is None or bar[3]<=0 for bar in history): return None
    if not (sum(bar[4] for bar in history[-6:])>0 and sum(bar[4] for bar in history[-30:-6])>0):
        return None
    closes=[bar[3] for bar in history[-25:]]
    change_6=closes[-1]/closes[-7]-1.
    change_24=closes[-1]/closes[0]-1.
    deltas=[b-a for a,b in zip(closes[-15:-1],closes[-14:],strict=True)]
    movement=sum(map(abs,deltas))
    strength=sum(v for v in deltas if v>0)/movement if movement else .5
    average=fmean(closes[1:])
    volatility=sqrt(fmean((x-average)**2 for x in closes[1:]))
    standard=(closes[-1]-average)/volatility if volatility else 0.
    return change_6,change_24,strength,standard

def rank(features):
    observed={s:r for s,r in features.items() if r is not None}
    advancing=sum(r[1]>0 for r in observed.values())
    n=len(observed)
    merit={}
    if n>=4:
        if advancing*5>=n*3:
            for sym,(r6,r24,_,_) in observed.items():
                if min(r6,r24)>0: merit[sym]=r24
        elif advancing*5<=n*2:
            for sym,(_,_,rsi,z) in observed.items():
                if z< -1.75 and rsi<.4: merit[sym]=-z
    leader=min(merit,key=lambda s:(-merit[s],s),default=None)
    return n,advancing,leader

def features_at(raw,d):
    return {sym:measures([bars.get(t) for t in range(d-168*H,d,H)]) for sym,bars in raw.items()}

def value(stake,ratio,q,fixed):
    retention=(1_000_000-q)/1_000_000
    after=floor(stake*(retention**2)*ratio)
    return after-stake-2*fixed

def buy_and_sell(bars,d):
    entry=d+H
    due=entry+24*H
    opening=bars.get(entry)
    if not opening or opening[0]<=0: return entry,'no_entry',None
    initial=opening[0]
    for t in range(entry,due,H):
        row=bars.get(t)
        if not row or row[0]<=0: return t,'held_missing',None
        if row[2]<=initial*.85: return t,'stop',min(.85,row[0]/initial)
    row=bars.get(due)
    if not row or row[0]<=0: return due,'exit_missing',None
    return due,'time',row[0]/initial

def sol_reference(raw,a,b):
    data=raw['SOLUSDT']
    if any(not data.get(t) or data[t][0]<=0 for t in range(a+H,b,H)): return None
    return data[b-H][0]/data[a+H][0]

def originals():
    hourly,ledger,amounts=manifest()
    meta=json.loads(exact('inputs/majors.json',hourly['json']))
    require(tuple(meta['symbols'])==SYMS and meta['sha']==hourly['bin'],'roster')
    data=exact('inputs/majors.bin',hourly['bin'])
    n=meta['hours']
    require(len(data)==len(SYMS)*n*BAR.size and meta['start']+n*H==meta['end'],'hour count')
    def partial(a,b):
        require(meta['start']<=a<b<=meta['end'],'historical bounds')
        return {s:{t:BAR.unpack_from(data,(n*j+(t-meta['start'])//H)*BAR.size)
                for t in range(a,b,H)} for j,s in enumerate(SYMS)}
    return partial,hourly,ledger,amounts

def price_path(rows,stake,q,fee):
    return [value(stake,r['ratio'],q,fee) for r in rows]

def largest(values):
    winner=max(values,key=values.get,default=None)
    return (winner,values[winner]) if winner is not None and values[winner]>0 else (None,0)

def by_month(rows,pnl,labels):
    return {m:sum(net for r,net in zip(rows,pnl,strict=True) if month(r['sale'])==m) for m in labels}

def fund(rows,pnl,cap,cash,debit):
    for r,amount in zip(rows,pnl,strict=True):
        if debit>cap or 10*debit>cash: return None,r['decision']
        cash+=amount
    return cash,None

def calendar_path(raw,a,b,feature_reference=None):
    reviews=[]
    events=[]
    first_unknown=None
    last_sale=a-1
    for t in range(a,b,6*H):
        features=features_at(raw,t)
        if feature_reference is not None:
            for name,observed in features.items():
                archived=feature_reference[t][name]
                require(archived==observed,f'feature mismatch {name} {t}')
        n,up,leader=rank(features)
        if first_unknown is not None and first_unknown<t: code='frozen'
        elif not leader: code='quiet'
        elif t<=last_sale: code='busy'
        elif t+25*H>=b: code='late'
        else:
            code='ordered'
            at,reason,ratio=buy_and_sell(raw[leader],t)
            events.append([t,leader,t+H,at,reason,None if ratio is None else ratio.hex()])
            if reason!='no_entry':
                last_sale=at
                if ratio is None:
                    first_unknown=at
        reviews.append([t,n,up,leader,code])
    passive=sol_reference(raw,a,b)
    return dict(reviews=reviews,events=events,sol_ratio=None if passive is None else passive.hex())

def observations(cal):
    require(cal['sol_ratio'] is not None,'SOL gap')
    rows=[]
    for d,s,entry,sale,why,ratio_hex in cal['events']:
        require(ratio_hex is not None and why in ('time','stop'),'unpriced selection')
        require(entry==d+H and entry<=sale<=d+25*H and (not rows or d>rows[-1]['sale']),
                'one position at a time')
        rows.append(dict(decision=d,symbol=s,entry=entry,sale=sale,reason=why,ratio=float.fromhex(ratio_hex)))
    return rows

def path_account(window,case,rate,rows,sol_ratio,labels):
    ident=dict(window=window,case=case,rate=rate)
    capital,stake,cap=CASES[case]
    q,fee=RATES[rate]
    debit=stake+fee
    gross=sum(price_path(rows,stake,0,0))
    changes=price_path(rows,stake,q,fee)
    settled,first=fund(rows,changes,cap,capital,stake+2*fee)
    funded=next((i for i,r in enumerate(rows) if r['decision']==first),len(changes))
    by_sale={r['sale']:v for r,v in zip(rows,changes,strict=True)}
    require(len(by_sale)==len(changes),'duplicate sales')
    booked=by_month(rows,changes,labels)
    payments=Counter(month(r['entry']) for r in rows)
    paid=Counter(month(r['sale']) for r in rows)
    net=sum(changes)
    monthly=[]
    opening=cash=capital
    for key in labels:
        n=paid[key]
        amount=booked[key]
        debited=payments[key]*debit
        received=amount+n*debit
        cash+=received-debited
        ending=opening+amount
        carry=ending-cash
        require(carry in (0,debit),'unsettled balance')
        monthly.append(dict(**ident,month=key,opening=opening,n=n,net=amount,end=ending,
                            debits=debited,credits=received,cash_end=cash,open_cost=carry))
        opening=ending
    require(opening==cash==capital+net,'cash reconciliation')
    best_sale,sale_gain=largest(by_sale)
    best_month,month_gain=largest(booked)
    def remove(criterion):
        filtered=[(r,v) for r,v in zip(rows,changes,strict=True) if not criterion(r)]
        updated=[r for r,v in filtered]
        gains=[v for r,v in filtered]
        endpoint,_=fund(updated,gains,cap,capital,stake+fee*2)
        return len(filtered),endpoint
    sale_count,no_sale_end=remove(lambda r:r['sale']==best_sale)
    month_count,no_month_end=remove(lambda r:month(r['sale'])==best_month)
    peak=cash=capital
    draw=0
    for change in changes:
        cash+=change
        peak=max(peak,cash)
        draw=max(draw,peak-cash)
    count=len(rows)
    account=dict(**ident,start=capital,principal=stake,ceiling=cap,n=count,gross=gross,
                 proportional_only=net+count*2*fee,fixed_only=gross-count*2*fee,net=net,
                 debits=count*debit,credits=net+count*debit,wins=sum(v>0 for v in changes),
                 stops=sum(r['reason']=='stop' for r in rows),draw=draw,sol=value(stake,sol_ratio,q,fee),
                 budget_end=settled,first_block=first,best_sale=sale_gain,no_sale_net=net-sale_gain,
                 no_sale_n=sale_count,best_month=month_gain,no_month_net=net-month_gain,
                 no_month_n=month_count,above_one=sum(r['net']*100>r['opening'] for r in monthly),
                 above_fixed=sum(v*100>capital for v in booked.values()),
                 positive_months=sum(v>0 for v in booked.values()),
                 negative_months=sum(v<0 for v in booked.values()),
                 at_least_ten_thousand=sum(v>=10000000000 for v in booked.values()))
    return dict(account=account,monthly=monthly,changes=changes,funded=funded,
                no_sale_end=no_sale_end,no_month_end=no_month_end,funded_change=sum(changes[:funded]))

def accounts(window,cal,a,b):
    events=observations(cal)
    sol=float.fromhex(cal['sol_ratio'])
    return {case+'|'+rate:path_account(window,case,rate,events,sol,months(a,b))
            for case in CASES for rate in RATES}

def dates_in_month(key):
    year,m=(int(s) for s in key.split('-'))
    return calendar.monthrange(year,m)[1]*24

def parse_zip(symbol,key,compressed,checkfile):
    name=f'{symbol}-1h-{key}'
    require(0<len(compressed)<=250000 and 0<len(checkfile)<=220,'file size '+name)
    expected=[sha(compressed),name+'.zip']
    require(checkfile.decode('ascii').split()==expected,'checksum '+name)
    with zipfile.ZipFile(io.BytesIO(compressed),'r') as z:
        require(z.namelist()==[name+'.csv'] and 0<z.infolist()[0].file_size<=350000,
                'archive structure '+name)
        data=z.read(name+'.csv')
    result={}
    count=dates_in_month(key)
    t=stamp(key)
    rows=csv.reader(io.StringIO(data.decode('ascii')),strict=True)
    for idx,row in zip(range(count),rows,strict=True):
        current=t+idx*H
        require(len(row)==12 and int(row[0])==current*10**6 and
                int(row[6])==(current+H)*10**6-1,'microsecond range '+name)
        o,h,l,c,v,quote,buy,paid=(float(row[j]) for j in (1,2,3,4,5,7,9,10))
        trades=int(row[8])
        require(all(map(isfinite,(o,h,l,c,v,quote,buy,paid))) and
                0<l<=min(o,c)<=max(o,c)<=h and 0<=buy<=v and 0<=paid<=quote and
                min(trades,v,quote)>0 and .999*l*v<=quote<=1.001*h*v,'OHLC '+name)
        result[current]=(o,h,l,c,quote,float(trades),paid)
    return result

def pair(root,record,check_digest):
    sym,key=record['symbol'],record['month']
    name=sym+'-1h-'+key+'.zip'
    total=dates_in_month(key)
    require(sym in SYMS and name==record['file'] and record['bars']==record['hours']==total and
            not record['inactive'],'file inventory '+name)
    payload=root/name
    check_path=root/(name+'.CHECKSUM')
    for p,limit in ((payload,250000),(check_path,220)):
        require(p.resolve()==p and p.is_file() and 0<p.stat().st_size<=limit,'size or path '+p.name)
    raw=payload.read_bytes()
    companion=check_path.read_bytes()
    require(sha(raw)==record['sha256'],'data pin '+name)
    if check_digest:
        require(sha(companion)==record['checksum_sha256'],'companion pin '+name)
    return parse_zip(sym,key,raw,companion)

def prior_anchors(partial):
    index='761391255516741359daed3bdceb84a03d897089060fac157ae9127a4e9ec078'
    sources=json.loads(exact('../pip-leap/architecture/manifest.json',index))['sources']
    july=partial(stamp('2026-07'),stamp('2026-08'))
    rows=[r for r in sources if r['month']=='2026-07']
    require(len(rows)==7 and set(r['symbol'] for r in rows)==set(SYMS),'seven pairs in July')
    for record in rows:
        sym=record['symbol']
        archive=LAB.parent/('pip-eight-evidence/macro-archive' if sym=='BTCUSDT'
                            else 'pip-leap/architecture/archive')
        observed=pair(archive,record,False)
        require(july[sym]==observed,'July warm-up '+sym)
    return {s:sha(b''.join(BAR.pack(*row) for row in july[s].values())) for s in SYMS}

def archived_features(a,b,bindings):
    raw=exact('inputs/majors.jsonl',bindings['jsonl'])
    origin=json.loads(exact('inputs/majors.json',bindings['json']))['start']
    subset={}
    for line in raw.splitlines():
        i,_,values=json.loads(line)
        t=origin+H*i
        if a<=t<b:
            require(t not in subset,'duplicated score')
            subset[t]={s:None if v is None else (v[1],v[2],v[9],v[11])
                       for s,v in zip(SYMS,values,strict=True)}
    require(list(subset)==list(range(a,b,6*H)),'original grids')
    return subset

def verify_prior(cal,accounts,ledger,pins):
    rows=observations(cal)
    old=json.loads(exact('run01/arm-11.json',ledger))
    require(old['arm']==11 and old['plan']==PINS['protocol.json'],'rule 11 archive')
    base=next(r for r in old['books']['majors']['outcomes']
              if r['phase']=='validation' and r['scenario']=='standard')
    require(len(rows)==len(base['trades'])==124,'original sales')
    closed=8_000_000
    for r,raw in zip(rows,base['trades'],strict=True):
        gain=value(620000,r['ratio'],2000,3100)
        closed+=gain
        require(raw==[r['decision'],r['symbol'],r['entry'],r['sale'],r['reason'],620000,
                      round(r['ratio'],12),gain,closed],'original sale cash')
    audit=Counter()
    for _,_,_,leader,code in cal['reviews']:
        audit['reviews']+=1
        if leader: audit['signals']+=1
        if code=='busy': audit['overlap']+=1
        if code=='late': audit['window_end']+=1
    audit.update(r['reason'] for r in rows)
    require(dict(audit)==base['audit'],'original audit')
    ref=accounts['small|standard']['account']
    for k,stat in [('hold_sol','sol'),('n','n'),('net','net'),('draw','draw'),('wins','wins'),
                   ('without_best','no_sale_net')]:
        require(base[k]==ref[stat],'original statistic '+k)
    def previous(name):
        return exact('teams/scale_question/'+name,pins[name])
    sales=[r for r in json.loads(previous('Original.json')) if r['window']=='validation']
    require(sales==[dict(window='validation',decision=d,symbol=s,entry=e,sale=t,reason=w,ratio_hex=r)
                    for d,s,e,t,w,r in cal['events']],'original hex ratios')
    def applicable(r):
        return r['window']=='validation' and r['case'] in CASES and r['rate'] in RATES
    def label(r):
        return r['case']+'|'+r['rate']
    summaries={label(r):r for r in json.loads(previous('Accounts.json')) if applicable(r)}
    monthly=[r for r in json.loads(previous('Monthly.json')) if applicable(r)]
    detail=[r for r in csv.DictReader(io.StringIO(previous('Sales.csv').decode('ascii'))) if applicable(r)]
    require(len(summaries)==6 and len(monthly)==36 and len(detail)==744,'PIP-197 matched size')
    for key,report in accounts.items():
        require(summaries[key]==report['account'],'PIP-197 account '+key)
        require([r for r in monthly if label(r)==key]==report['monthly'],'PIP-197 monthly '+key)
        observed=[r for r in detail if label(r)==key]
        require([int(r['net']) for r in observed]==report['changes'],'PIP-197 changes '+key)
        for actual,r in zip(observed,rows,strict=True):
            require(int(actual['decision'])==r['decision'] and actual['symbol']==r['symbol']
                    and actual['ratio_hex']==r['ratio'].hex(),'PIP-197 timed sale')
    return dict(grids=len(cal['reviews']),feature_tuples=len(cal['reviews'])*7,original_sales=len(rows),
                original_counts=dict(audit),all_sizes_priced=len(detail),accounts=len(summaries),months=len(monthly),
                warmup_hours=744*7)

def method_seal(create=False):
    import runpy
    manifest()
    plan=sha((HERE.parent/'Plan.md').read_bytes())
    schema=sha((HERE.parent/'Schema.md').read_bytes())
    require(plan=='888852d84e336076a61a7d627ca5c3a7b4c1e0f5e5155cc258beceb05d2e4d32','PIP-200 plan')
    require(schema=='9ce6d8945306587667b22dd5536987c9e0338bdc452175b82e7a1641a200a822','PIP-200 schema')
    checks=runpy.run_path(str(HERE/'checks.py'))['run'](globals())
    files={p:sha((HERE/p).read_bytes()) for p in
           ('replay.py','checks.py','Design.md','../../scale_question/Plan.md','../../scale_question/Schema.md')}
    require(len(set(checks))==len(checks)>=40,'preflight count')
    return seal('Frozen.json',dict(plan=plan,schema=schema,inputs=PINS,files=files,checks=checks),create)

def fixture(lock):
    partial,bindings,ledger,pins=originals()
    july=prior_anchors(partial)
    left,right=stamp('2025-08'),stamp('2026-02')
    data=partial(left-168*H,right)
    require(all(isfinite(x) and x>0 for prices in data.values() for row in prices.values()
                for x in row[:6]),'historical active bars')
    previous=archived_features(left,right,bindings)
    cal=calendar_path(data,left,right,previous)
    results=accounts('validation',cal,left,right)
    counts=verify_prior(cal,results,ledger,pins)
    require(method_seal()==lock,'calculation changed')
    files={'FixtureCalendar.json':snapshot('FixtureCalendar.json',cal),
           'FixtureResults.json':snapshot('FixtureResults.json',results)}
    print('validation verified',seal('Fixture.json',dict(method=lock,july=july,counts=counts,outputs=files),True),
          files,counts)

def released(lock,operator_sha):
    require(len(operator_sha)==64 and all(x in '0123456789abcdef' for x in operator_sha),'operator digest')
    proof=json.loads((HERE/'Fixture.json').read_bytes())['sealed']
    require(proof['method']==lock,'validation must use the sealed method')
    for file,identity in proof['outputs'].items():
        require(sha((HERE/file).read_bytes())==identity,'fixture altered')
    base=LAB/'later_archive'
    signed=(base/'Manifest.json').read_bytes()
    require(sha(signed)==operator_sha,'release digest')
    info=json.loads(signed)
    require(info['complete'] is True and len(info['sources'])==28,'incomplete release')
    left,right=stamp('2026-08'),stamp('2026-12')
    expected={(s,m) for s in SYMS for m in months(left,right)}
    require({(r['symbol'],r['month']) for r in info['sources']}==expected,'exact month inventory')
    partial,_,_,_=originals()
    warm=partial(stamp('2026-07'),left)
    for s in SYMS:
        require(sha(b''.join(BAR.pack(*row) for row in warm[s].values()))==proof['july'][s],
                'warm-up changed '+s)
    for source in info['sources']:
        s=source['symbol']
        require(type(source['hours']) is int and type(source['bars']) is int and
                type(source['inactive']) is int and source['inactive']==0,
                'active hour contract '+source['file'])
        validated=pair(base,source,True)
        require(warm[s].keys().isdisjoint(validated.keys()),'repeated price hour')
        warm[s].update(validated)
    required=set(range(stamp('2026-07'),right,H))
    require(all(series.keys()==required for series in warm.values()),'not every hour verified')
    calendar_result=calendar_path(warm,left,right)
    require(len(calendar_result['reviews'])==488,'calendar duration')
    calculations=accounts('extension',calendar_result,left,right)
    require(method_seal()==lock and sha((base/'Manifest.json').read_bytes())==operator_sha,'change during calculation')
    records={'Calendar.json':snapshot('Calendar.json',calendar_result),
             'Results.json':snapshot('Results.json',calculations)}
    receipt=dict(method=lock,validation=sha((HERE/'Fixture.json').read_bytes()),source=operator_sha,
                 documents=28,hours=len(SYMS)*(right-left)//H,results=records)
    print('extension verified',seal('Receipt.json',receipt,True),records)

def main():
    require(sys.version_info[:2]==(3,12) and sys.flags.isolated and sys.flags.no_site and
            sys.dont_write_bytecode,'use Python 3.12 -I -S -B')
    args=sys.argv[1:]
    require(args in (['seal'],['fixture']) or (len(args)==2 and args[0]=='extension'),
            'use seal, fixture, or extension with the released manifest digest')
    method=method_seal(args==['seal'])
    if args==['seal']: print(method)
    elif args==['fixture']: fixture(method)
    else: released(method,args[1])

if __name__=='__main__':
    main()

