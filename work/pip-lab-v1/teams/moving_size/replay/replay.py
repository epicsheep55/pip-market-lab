"""PIP-205 independent linked-ledger audit. Read public archive snapshots only."""
from collections import Counter
from datetime import datetime,UTC
from pathlib import Path
from math import isfinite,floor
from struct import Struct
import calendar,csv,hashlib,io,json,sys,zipfile

HERE=Path(__file__).resolve().parent
LAB=HERE.parents[2]
PINS={
    'teams/scale_question/Receipt.json':'d6e4f9b73dc679c9d219d1abbae5a21798ef2b0f8f03d0369e8891198359ff53',
    'teams/later_prices/Receipt.json':'2c47b01df465b4a07ba00f9877d59919059ba9e21db4ab5a3fb4fd3ccd147c42',
    'inputs/majors.json':'1ad74670e29771cdcafae4ba828b389dac7309f3ef3a6da488ef2c6c653cbe32',
    'later_archive/Manifest.json':'d3bf659e2ffd8cfc24c7777da16c094f2b2f361e4b2ae84b907abe9a39130ed6'}
H=3600
NAMES=('BNBUSDT','BTCUSDT','ETHUSDT','SOLUSDT','TAOUSDT','XRPUSDT','ZECUSDT')
INITIAL=40_000_000_000
TICKET=3_100_000_000
FLAT_CAP=4_100_000_000
PER_MONTH=4_000_000_000
YEAR_TARGET=12*PER_MONTH
FEES={'lower':(1000,310),'standard':(2000,3100),'higher':(5000,6200)}

def verify(condition,reason):
    if not condition: raise ValueError(reason)

def stamp(month):
    return int(datetime.fromisoformat(month+'-01T00:00:00+00:00').timestamp())

LEFT,SPLIT,TWELVE,END=map(stamp,('2025-08','2026-02','2026-08','2026-12'))
def month(t):
    return datetime.fromtimestamp(t,UTC).strftime('%Y-%m')

def digest(data):
    return hashlib.sha256(data).hexdigest()

def read(name,pin):
    raw=(LAB/name).read_bytes()
    verify(digest(raw)==pin,'source changed '+name)
    return raw

def write(name,body):
    p=HERE/name
    if not p.exists():
        with p.open('x',encoding='ascii',newline='\n') as fp:
            json.dump(body,fp,sort_keys=True,separators=(',',':'),allow_nan=False)
            fp.write('\n')
    verify(json.loads(p.read_bytes())==body,'retained content changed '+name)
    return digest(p.read_bytes())

def record(name,body,create=False):
    p=HERE/name
    if create and not p.exists():
        write(name,dict(utc=datetime.now(UTC).isoformat(),sealed=body))
    verify(json.loads(p.read_bytes())['sealed']==body,'seal changed '+name)
    return digest(p.read_bytes())

def inventory():
    old,extra,meta,release=[json.loads(read(name,h)) for name,h in PINS.items()]
    verify(extra['inputs']['manifest']==PINS['later_archive/Manifest.json'],'manifest linkage')
    verify(old['sha256']['Original.json']=='1cba89d95487919a57d7409fc33591fe4449ccda5a6a941fafa0837540550288',
           'PIP-197 schedule')
    verify(extra['records']['Calendar.json']=='c67843d28fc3fdb35d997e28778fb335ffd215b926e95f48ba49c3c4145bd1cf',
           'PIP-200 schedule')
    verify(tuple(meta['symbols'])==NAMES and meta['end']==TWELVE,'prior tape')
    verify(release['complete'] is True and len(release['sources'])==28,'complete prices required')
    pairs={(s,m) for s in NAMES for m in ('2026-08','2026-09','2026-10','2026-11')}
    verify({(r['symbol'],r['month']) for r in release['sources']}==pairs,'month coverage')
    return old['sha256'],extra,meta,release['sources']

def raw_prices(meta,archives,prior):
    """Create each hourly open and low from the original price sources."""
    history=read('inputs/majors.bin',meta['sha'])
    fetch=Struct('<7d')
    verify(meta['hours']*56*7==len(history),'length')
    all_prices={}
    for j,symbol in enumerate(NAMES):
        quotes={}
        for t in range(LEFT,TWELVE,H):
            offset=j*meta['hours']+(t-meta['start'])//H
            op,hi,lo,cl,vol,count,side=fetch.unpack_from(history,offset*fetch.size)
            verify(0<lo<=min(op,cl)<=max(op,cl)<=hi and 0<=side<=vol and min(vol,count)>0,
                   'prior active bar')
            quotes[t]=(op,lo)
        all_prices[symbol]=quotes
    for r in archives:
        sym,key=r['symbol'],r['month']
        file=f'{sym}-1h-{key}.zip'
        expected=calendar.monthrange(*map(int,key.split('-')))[1]*24
        verify(file==r['file'] and r['hours']==r['bars']==expected and r['inactive']==r['missing']==0,
               'archive labels')
        blob=read('later_archive/'+file,r['sha256'])
        check=read('later_archive/'+file+'.CHECKSUM',r['checksum_sha256'])
        verify(prior[sym+'|'+key]==dict(hours=expected,side=digest(check),zip=digest(blob)),
               'archive chain of custody')
        verify(check.decode('ascii').split()==[digest(blob),file] and len(check)<=220 and len(blob)<=250000,
               'checksum')
        with zipfile.ZipFile(io.BytesIO(blob)) as z:
            csv_name=file[:-4]+'.csv'
            verify(z.namelist()==[csv_name] and z.getinfo(csv_name).file_size<=350000,'single CSV')
            parsed=csv.reader(io.StringIO(z.read(csv_name).decode('ascii')),strict=True)
            for i,row in zip(range(expected),parsed,strict=True):
                t=stamp(key)+i*H
                verify(len(row)==12 and int(row[0])==t*10**6 and int(row[6])==(t+H)*10**6-1,
                       'hour boundaries')
                o,h,l,c,v,q,b,u=(float(row[a]) for a in (1,2,3,4,5,7,9,10))
                verify(all(map(isfinite,(o,h,l,c,v,q,b,u))) and 0<l<=min(o,c)<=max(o,c)<=h
                       and min(v,q,int(row[8]))>0 and 0<=b<=v and 0<=u<=q and
                       .999*l*v<=q<=1.001*h*v,'active bar')
                verify(t not in all_prices[sym],'duplicate')
                all_prices[sym][t]=(o,l)
    timeline=set(range(LEFT,END,H))
    verify(all(q.keys()==timeline for q in all_prices.values()),'all dates are needed')
    return all_prices

def execution(prices,decision):
    buy=decision+H
    sell=buy+24*H
    p=prices[buy][0]
    verify(p>0,'missing entry')
    for t in range(buy,sell,H):
        op,low=prices[t]
        verify(min(op,low)>0,'missing held price')
        if low<=.85*p: return t,'stop',min(.85,op/p)
    verify(prices[sell][0]>0,'missing sale')
    return sell,'time',prices[sell][0]/p

def link(old,extra,data):
    p197=json.loads(read('teams/scale_question/Original.json',old['Original.json']))
    p200=json.loads(read('teams/later_prices/Calendar.json',extra['records']['Calendar.json']))
    joined=[]
    last=LEFT-1
    for label,left,right,length in [('validation',LEFT,SPLIT,124),('later',SPLIT,TWELVE,124),
                                     ('extension',TWELVE,END,83)]:
        if label=='extension':
            chunk=p200['events']
        else:
            chunk=[[r['decision'],r['symbol'],r['entry'],r['sale'],r['reason'],r['ratio_hex']]
                   for r in p197 if r['window']==label]
        verify(len(chunk)==length,'window size')
        for d,symbol,buy,sell,why,encoded in chunk:
            verify(d%21600==0 and d>last and left<=d and d+25*H<right and buy==d+H,'original schedule')
            q,kind,r=execution(data[symbol],d)
            verify((q,kind,r.hex())==(sell,why,encoded),'recorded trade differs')
            joined.append((d,symbol,buy,sell,why,r))
            last=sell
    verify(len(joined)==331,'331 fixed events')
    return joined

def fixed_solana(tape,end):
    first=LEFT+H
    for t in range(first,end,H):
        verify(tape.get(t) and tape[t][0]>0,'SOL coverage')
    return tape[end-H][0]/tape[first][0]

def charge(principal,ratio,cost):
    q,fee=FEES[cost]
    retention=(1000000-q)/1000000
    debit=principal+fee
    credit=floor(principal*(retention**2)*ratio)-fee
    return debit,credit

def size(cash,proportional):
    if proportional:
        return (cash*31//4_000_000)*10_000
    return TICKET

def feasible(cash,ticket,fee,proportional):
    expense=ticket+fee*2
    return (ticket>0 and expense*10<=cash and (proportional or expense<=FLAT_CAP))

def execute(orders,moving,cost,omit=None):
    """Carry one account from the start, recomputing each independent debit after an omission."""
    settled=INITIAL
    trades=[]
    block=None
    for d,symbol,entry,sale,why,ratio in orders:
        if d==omit: continue
        stake=size(settled,moving)
        if not feasible(settled,stake,FEES[cost][1],moving):
            block=d
            break
        debit,credit=charge(stake,ratio,cost)
        pnl=credit-debit
        gross=floor(stake*ratio)-stake
        trades.append([d,symbol,entry,sale,why,ratio.hex(),settled,stake,debit,credit,gross,pnl,settled+pnl])
        settled+=pnl
    verify(settled==INITIAL+sum(t[11] for t in trades),'settled net')
    return trades,block

def monthly(trades,left,right,block):
    labels=sorted({month(t) for t in range(left,right,24*H)})
    opening=cash=INITIAL
    result=[]
    for key in labels:
        if block is not None and month(block)<=key: break
        bought=[r for r in trades if month(r[2])==key]
        sold=[r for r in trades if month(r[3])==key]
        interest=sum(r[11] for r in sold)
        debit=sum(r[8] for r in bought)
        credit=sum(r[9] for r in sold)
        outstanding=[r[8] for r in trades if month(r[2])<=key<month(r[3])]
        closing=opening+interest
        cash+=credit-debit
        verify(len(outstanding)<=1 and closing==cash+sum(outstanding),'monthly carry '+key)
        result.append(dict(month=key,opening=opening,buys=len(bought),n=len(sold),net=interest,end=closing,
                           debits=debit,credits=credit,cash_end=cash,open_cost=sum(outstanding)))
        opening=closing
    return result

def prefix(orders,moving,cost,end,sol):
    active=[r for r in orders if r[0]<end]
    verify(all(r[3]<end for r in active),'trade crosses prefix')
    events,block=execute(active,moving,cost)
    periods=monthly(events,LEFT,end,block)
    count=len(events)
    debits=sum(r[8] for r in events)
    credits=sum(r[9] for r in events)
    gains=credits-debits
    gross=sum(r[10] for r in events)
    fixed=2*count*FEES[cost][1]
    high=INITIAL
    draw=0
    for row in events:
        high=max(high,row[12])
        draw=max(draw,high-row[12])
    p=[row[7] for row in events]
    buy,sell=charge(TICKET,sol,cost)
    stats=dict(n=count,wins=sum(row[11]>0 for row in events),stops=sum(row[4]=='stop' for row in events),
               gross=gross,fixed=fixed,proportional=gross-gains-fixed,debits=debits,credits=credits,
               draw=draw,minimum=min(p,default=None),maximum=max(p,default=None),first_block=block,sol=sell-buy)
    if block is not None:
        stats.update(dict.fromkeys(('net','end','best','best_decision','no_best_net','no_best_n',
                                   'no_best_block','four','ten','negative','positive')))
    else:
        best=max((row for row in events if row[11]>0),key=lambda r:r[11],default=None)
        decision=best[0] if best else None
        contribution=best[11] if best else 0
        excluded,stop=execute(active,moving,cost,decision)
        residual=None if stop is not None else sum(r[11] for r in excluded)
        if not moving and stop is None:
            verify(residual==gains-contribution,'fixed subtraction')
        verify(sum(v['net'] for v in periods)==gains and periods[-1]['end']==INITIAL+gains,'period sum')
        stats.update(net=gains,end=INITIAL+gains,best=contribution,best_decision=decision,
                     no_best_net=residual,no_best_n=len(excluded),no_best_block=stop,
                     four=sum(r['net']>=PER_MONTH for r in periods),
                     ten=sum(r['net']>=10_000_000_000 for r in periods),
                     negative=sum(r['net']<0 for r in periods),positive=sum(r['net']>0 for r in periods))
    return events,periods,stats

def calculate(orders,prices):
    controls={t:fixed_solana(prices['SOLUSDT'],t) for t in (TWELVE,END)}
    out={}
    for policy in ('moving','flat'):
        for cost in FEES:
            annual,first,year=prefix(orders,policy=='moving',cost,TWELVE,controls[TWELVE])
            trades,periods,full=prefix(orders,policy=='moving',cost,END,controls[END])
            verify(annual==trades[:len(annual)] and first==periods[:len(first)],'uninterrupted equity')
            out[policy+'|'+cost]=dict(trades=trades,monthly=periods,year=year,full=full)
    return out,controls

def parallel_check(paths,old,extra):
    """Known flat changes must survive linking, up to each funding failure."""
    past=read('teams/scale_question/Sales.csv',old['Sales.csv']).decode('ascii')
    rows=[r for r in csv.DictReader(io.StringIO(past)) if r['case']=='scaled']
    later=json.loads(read('teams/later_prices/Results.json',extra['records']['Results.json']))
    confirmations={}
    for rate in FEES:
        changes=[int(r['net']) for r in rows if r['rate']==rate]+later['scaled|'+rate]['changes']
        decisions=[r[11] for r in paths['flat|'+rate]['trades']]
        verify(len(changes)==331 and decisions==changes[:len(decisions)],'independent fixed change '+rate)
        confirmations[rate]=len(decisions)
    return confirmations

def conclusions(paths):
    note={}
    for label,account in paths.items():
        year=account['year']
        full=account['full']
        all_known=full['net'] is not None
        tail=full['net']-year['net'] if all_known else None
        if all_known:
            verify(tail==sum(m['net'] for m in account['monthly'][12:]),'last four months')
        monthly=account['monthly'][:12]
        note[label]=dict(first_year_target=year['net'] is not None and year['net']>=YEAR_TARGET,
                         all_twelve_at_four=len(monthly)==12 and year['four']==12,
                         last_four_change=tail,
                         strongest_first_year_month=max((r['net'] for r in monthly),default=None),
                         weakest_first_year_month=min((r['net'] for r in monthly),default=None))
    return note

def matched(paths,orders):
    annual={}
    comparison={}
    for key,path in paths.items():
        annual[key]={}
        rate=key.split('|')[1]
        for horizon,count in [('year',12),('full',16)]:
            summary=path[horizon]
            complete=summary['net'] is not None
            funded=path['trades'][:summary['n']]
            diagnostics=dict(complete=complete,actual=summary['n'],
                             above_previous_principal=sum(t[7]>TICKET for t in funded),
                             above_previous_all_in=sum(t[7]+2*FEES[rate][1]>FLAT_CAP for t in funded),
                             crosses= [r['month'] for r in path['monthly'][:count] if r['open_cost']>0])
            tests=dict(funded=complete,at_least_100=summary['n']>=100,
                       beats_cash=summary['net']>0 if complete else None,
                       beats_sol=summary['net']>summary['sol'] if complete else None,
                       after_deletion=summary['no_best_net']>0 if summary['no_best_net'] is not None else None)
            annual[key][horizon]=dict(**diagnostics,tests=tests)
    for rate in FEES:
        moving=paths['moving|'+rate]
        flat=paths['flat|'+rate]
        diff={}
        for horizon in ('year','full'):
            a,b=moving[horizon]['net'],flat[horizon]['net']
            diff[horizon]=(a-b) if None not in (a,b) else None
        diff['extension']=diff['full']-diff['year'] if None not in diff.values() else None
        diff['positive_all']=all(x is not None and x>0 for x in diff.values())
        comparison[rate]=diff
    bridges=[]
    for limit in (SPLIT,TWELVE):
        previous=max(row[3] for row in orders if row[0]<limit)
        following=min(row[2] for row in orders if row[0]>=limit)
        verify(previous<limit<following,'boundary overlap')
        bridges.append(dict(boundary=limit,prior_exit=previous,next_entry=following,
                            elapsed_hours=(following-previous)//H))
    return dict(checkpoints=annual,moving_less_flat=comparison,cutoffs=bridges,
                improvement=all(comparison[r]['positive_all'] for r in ('standard','higher')))

def frozen(create=False):
    import runpy
    stamp_plan=digest((HERE.parent/'Plan.md').read_bytes())
    stamp_schema=digest((HERE.parent/'Schema.md').read_bytes())
    verify(stamp_plan=='c6df4c76322712613dbe18a221c9b9a7cdec2860064f9b5265da724112937d1d','plan')
    verify(stamp_schema=='f015218a97f1b1bcad93be0af1129c146b7dfcaab8823a70d812da4bcdb1eb9f','schema')
    digests={f:digest((HERE/f).read_bytes()) for f in ('replay.py','checks.py','Design.md')}
    evidence=runpy.run_path(str(HERE/'checks.py'))['run'](globals())
    verify(len(evidence)==len(set(evidence))>=30,'synthetic preflight')
    bindings=inventory()
    confirm=dict(ledger=bindings[0]['Original.json'],constant=bindings[0]['Sales.csv'],
                 calendar=bindings[1]['records']['Calendar.json'],relative=bindings[1]['records']['Results.json'],
                 tape=bindings[2]['sha'])
    return record('Frozen.json',dict(plan=stamp_plan,schema=stamp_schema,inputs=PINS,previous=confirm,
                                      files=digests,checks=evidence),create)

def main():
    verify(sys.version_info[:2]==(3,12) and sys.flags.isolated and sys.dont_write_bytecode and
           sys.flags.no_site,'use Python 3.12 -I -S -B')
    verify(sys.argv[1:] in (['seal'],['score']),'seal or score required')
    method=frozen(sys.argv[1]=='seal')
    if sys.argv[1]=='seal':
        print(method)
        return
    old,extra,meta,sources=inventory()
    historical=raw_prices(meta,sources,extra['inputs']['raw'])
    orders=link(old,extra,historical)
    out,holds=calculate(orders,historical)
    flat_counts=parallel_check(out,old,extra)
    details=dict(**matched(out,orders),income=conclusions(out))
    verify(frozen()==method,'seal drift')
    result=write('Paths.json',out)
    more=write('Diagnostics.json',details)
    proof=dict(method=method,paths=result,details=more,orders=len(orders),old_matches=flat_counts,
               priced_hours=sum(len(tape) for tape in historical.values()),
               sol_hex={str(t):v.hex() for t,v in holds.items()})
    print(record('Receipt.json',proof,True),proof)

if __name__=='__main__':
    main()


