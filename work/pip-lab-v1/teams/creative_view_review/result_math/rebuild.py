"""Independent PIP-176 numerical reference. Python 3.12 -B -I -S with local public tables only."""
from collections import Counter, defaultdict
from datetime import date, timedelta
from decimal import Decimal
from fractions import Fraction
from functools import lru_cache
from pathlib import Path
import csv, hashlib, io, json, sys

assert __debug__ and sys.version_info[:2] == (3,12)
assert sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode
ROOT = Path(__file__).resolve().parent
INPUT = ROOT.parents[2]/'three_places'
ASSETS = 'ADA ATOM BNB BTC DOGE ETC ETH LINK LTC TRX XLM XRP'.split()
DATES = {'early':('2020-01-01','2023-12-31'),'later':('2024-01-01','2026-11-30')}
CHARGES = {'standard':(998,6200),'stress':(995,12400)}
MODES = ('Keep','Replace','Reset','Hold','BTC','Cash')
START, TICKET = 8_000_000,620_000
DAY = timedelta(days=1)
hashes, data={},{}
checked = Counter()

def read(path):
    b=(INPUT/path).read_bytes()
    hashes[path]=hashlib.sha256(b).hexdigest()
    if path.endswith('json'):
        return json.loads(b)
    if path.endswith('csv'):
        return list(csv.DictReader(io.StringIO(b.decode('utf-8-sig'))))
    return b

def check(kind,expected,actual,context):
    if actual!=expected:
        raise ValueError((kind,context,'derived',expected,'source',actual))
    checked[kind]+=1

def save(path,b):
    p=ROOT/path
    if not p.exists() and '--write' in sys.argv:
        with p.open('xb') as f:
            f.write(b)
    assert p.read_bytes()==b,path

def span(a,b):
    return [a+i*DAY for i in range((b-a).days+1)]

def bars():
    read('Plan.md')
    check('plan freeze',read('Freeze.json')['sha256'],hashes['Plan.md'],'plan')
    dates=span(date(2019,11,1),date(2026,11,30))
    epoch=date(1970,1,1)
    for coin in ASSETS:
        prices=read(f'prices/{coin}.csv')
        proof=read(f'support/{coin}.csv')
        for d,p,s in zip(dates,prices,proof,strict=True):
            assert d.isoformat()==p['date']
            utc=(d-epoch).days*86_400_000
            assert int(s['open_ms'])==utc and int(s['close_ms'])==utc+86_399_999
            assert Decimal(s['volume'])>0 and int(s['trades'])>0
            prices_raw=[Decimal(p[k])*100_000_000 for k in ('open','high','low','close')]
            o,h,l,c=map(int,prices_raw)
            assert prices_raw==[o,h,l,c] and 0<l<=min(o,c)<=max(o,c)<=h
            assert (coin,d) not in data
            data[coin,d]=(o,l,c)
    checked['daily_price_and_support']=len(data)
    assert len(data)==31_044
    venue=read('Reference.json')['market']
    mins={r['symbol'][:-4]:str(Decimal(r['notional'][0]['minNotional']).normalize()) for r in venue}
    assert set(mins)==set(ASSETS) and min(map(Decimal,mins.values()))>Decimal('0.62')
    return mins

@lru_cache(None)
def rank(d):
    assert d.weekday()==0
    sat=d-2*DAY
    levels={s:Fraction(data[s,sat][2],data[s,sat-28*DAY][2]) for s in ASSETS}
    return tuple(k for k in sorted(ASSETS,key=lambda s:(-levels[s],s)) if levels[k]>1)

def replay(w,fee,mode,omit=''):
    start,end=map(date.fromisoformat,DATES[w])
    active=mode in ('Keep','Replace','Reset')
    dates=span(start,end)
    choices=[d for d in dates if d.weekday()==0 and d+6*DAY<=end]
    choices_set=set(choices)
    size=TICKET*(3 if mode=='BTC' else 1)
    per_thousand,both=CHARGES[fee]
    debit=size+both
    settled=cash=peak=START
    max_dd=Fraction(0)
    max_draw=maximum=lot_days=held_days=0
    peak_day=trough=from_peak=start
    recover=None
    portfolio={}
    sales,refusals,decisions,daily=[],[],[],[]
    by_year=Counter({str(d.year):0 for d in dates})
    by_asset=Counter()
    diag=Counter()
    def value(k,n,d=1):
        entry,opening=portfolio[k]
        return size*n*per_thousand**2//(d*opening*1_000_000)
    def close(k,why,n,divisor=1):
        nonlocal cash,settled
        paid=value(k,n,divisor)
        bought,o=portfolio.pop(k)
        gross=size*n//(o*divisor)-size
        net=paid-debit
        cash+=paid
        settled+=net
        by_year[str(day.year)]+=net
        by_asset[k]+=net
        assert settled==cash+debit*len(portfolio)
        sales.append(dict(ticker=k,entry=str(bought),exit=str(day),reason=why,stake=size,gross=gross,
                          net=net,cash=cash,costs=gross-net,fixed=both,credit=paid,realized=settled,
                          sequence=len(sales)+1,elapsed=(day-bought).days))
    def enter(k):
        nonlocal cash
        available=min(cash,820_000,settled//10)
        if mode!='BTC' and debit>available:
            refusals.append(dict(date=str(day),ticker=k,free=cash,settled=settled,required=debit,limit=available))
            return
        assert k not in portfolio and len(portfolio)<3 and cash>=debit
        portfolio[k]=(day,data[k,day][0])
        cash-=debit
    for day in dates:
        banned=set()
        if active:
            for k in sorted(portfolio):
                if 100*data[k,day][0]<=85*portfolio[k][1]:
                    banned.add(k)
                    close(k,'gap',data[k,day][0])
            if day in choices_set:
                leaders=[s for s in rank(day) if s!=omit]
                stay=leaders[:{'Keep':5,'Replace':3,'Reset':0}[mode]]
                for k in sorted(portfolio):
                    if k not in stay:
                        if mode!='Reset':
                            banned.add(k)
                        close(k,'reset' if mode=='Reset' else 'rank',data[k,day][0])
                if len(leaders)>=6:
                    for k in leaders[:3]:
                        if len(portfolio)<3 and k not in portfolio and k not in banned:
                            enter(k)
                else:
                    diag['breadth_blocks']+=1
                decisions.append(dict(date=str(day),known_close=str(day-2*DAY),positive=len(leaders),
                               top3=' '.join(leaders[:3]),open_after=' '.join(sorted(portfolio))))
        elif day==choices[0]:
            for k in {'Hold':['BNB','BTC','ETH'],'BTC':['BTC'],'Cash':[]}[mode]:
                enter(k)
        maximum=max(maximum,len(portfolio))
        held_days+=bool(portfolio)
        lot_days+=len(portfolio)
        if active:
            for k in sorted(portfolio):
                if 100*data[k,day][1]<=85*portfolio[k][1]:
                    close(k,'stop',85*portfolio[k][1],100)
        if day==end:
            for k in sorted(portfolio):
                close(k,'end',data[k,day][2])
        assert cash>=0 and cash+len(portfolio)*debit==settled
        equity=cash+sum(value(k,data[k,day][2]) for k in portfolio)
        if equity>peak:
            peak,peak_day=equity,day
        draw=peak-equity
        max_draw=max(draw,max_draw)
        loss=Fraction(draw,peak)
        if loss>max_dd:
            max_dd,from_peak,trough=loss,peak_day,day
            recover=None
        elif max_dd and equity>=peak and recover is None:
            recover=day
        daily.append(dict(date=str(day),positions=len(portfolio),cash=cash,settled=settled,equity=equity,high=peak,draw=draw))
    assert not portfolio and settled==cash==START+sum(x['net'] for x in sales)==START+sum(by_year.values())
    top=max(sales,key=lambda t:t['net'],default=None)
    core=dict(window=w,cost=fee,mode=mode,excluded=omit)
    gross=sum(x['gross'] for x in sales)
    entry_dates=Counter(x['entry'] for x in sales)
    tried=sorted({x['date'] for x in refusals})
    best=({**core,**top} if top else None)
    summary=dict(**core,final=settled,sales=len(sales),wins=sum(x['net']>0 for x in sales),gross=gross,
          fees=gross-(settled-START),net=settled-START,rejected=len(refusals),missing=0,stops=sum(
          x['reason'] in ('stop','gap') for x in sales),per_year=dict(by_year),per_asset=dict(by_asset),
          best=best,without_best=settled-START-max(0,top['net'] if top else 0),
          without_year=settled-START-max(0,max(by_year.values())),peak=peak,from_peak=str(from_peak),
          trough=str(trough),recovery=str(recover) if recover else None,drawdown_pct=round(float(100*max_dd),9),
          worst_usd_micro=max_draw,held_days=held_days,lot_days=lot_days,max_positions=maximum)
    extra=dict(first_day=str(start),last_day=str(end),eligible_mondays=len(decisions),entry_dates=len(entry_dates),
          multi_entry_dates=sum(n>1 for n in entry_dates.values()),distinct_declined_dates=len(tried),
          first_declined=tried[0] if tried else None,last_declined=tried[-1] if tried else None,
          first_purchase=min(entry_dates,default=None),final_sale=sales[-1]['exit'] if sales else None,
          gross_wins=sum(x['gross']>0 for x in sales),fixed=len(sales)*both,other_cost=summary['fees']-len(sales)*both,
          first_day_of_worst_drawdown=str(from_peak),entry_debit=debit if mode!='Cash' else None,
          required_capital=debit*10 if active else None,days=len(dates),same_day_sales=sum(x['elapsed']==0 for x in sales),
          no_breadth=diag['breadth_blocks'],exit_type=dict(Counter(x['reason'] for x in sales)))
    return summary,extra,{'Sales':sales,'Declined':refusals,'Daily':daily,'Decisions':decisions}

def grouped(source):
    a=defaultdict(list)
    for r in source:
        key=tuple(r.pop(k) for k in ('window','cost','mode','excluded'))
        a[key].append(r)
    return a

def main():
    minimum=bars()
    source={k:grouped(read(k+'.csv')) for k in ('Sales','Declined','Decisions','Daily')}
    accounts={(x['window'],x['cost'],x['mode'],x['excluded']):x for x in read('Accounts.json')}
    match=read('Match.json')['operator']
    assert all(hashes[f]==v for f,v in match.items())
    assert len(accounts)==72
    report={}
    keep_trades={}
    points=io.StringIO(newline='')
    writer=csv.writer(points,lineterminator='\n')
    writer.writerow(['window','cost','mode','date_utc','free','settled','equity','hold_three','cash_control'])
    for w in DATES:
        for fee in CHARGES:
            summary={}
            curves={}
            excluded={}
            for mode,omit in [(m,'') for m in MODES]+[('Keep',s) for s in ASSETS]:
                key=(w,fee,mode,omit)
                x,e,sets=replay(*key)
                for kind,rs in sets.items():
                    if omit and kind in ('Daily','Decisions'):
                        continue
                    saved=source[kind].pop(key,[])
                    check('row_count',len(rs),len(saved),(kind,key))
                    for i,(a,b) in enumerate(zip(rs,saved)):
                        check(kind,{j:str(v) for j,v in a.items()},b,(key,i))
                original=accounts.pop(key)
                check('account_fields',set(x),set(original),key)
                for label,v in x.items():
                    check('account_values',v,original[label],(key,label))
                if omit:
                    excluded[omit]=x['final']
                else:
                    summary[mode]={**x,**e}
                    curves[mode]=sets['Daily']
                    if mode=='Keep':
                        keep_trades[w,fee]=sets['Sales']
            for mode in MODES:
                for d,h in zip(curves[mode],curves['Hold'],strict=True):
                    writer.writerow([w,fee,mode,d['date'],d['cash'],d['settled'],d['equity'],h['equity'],START])
            report[w,fee]=dict(views=summary,omission_balances=excluded,
                       profitable_omissions=sum(x>START for x in excluded.values()))
    assert not accounts and all(not v for v in source.values())
    shared={}
    for w in DATES:
        standard,higher=[keep_trades[w,f] for f in CHARGES]
        n=len(higher)
        cols=('ticker','entry','exit','gross','reason')
        assert all(all(a[k]==b[k] for k in cols) for a,b in zip(standard[:n],higher,strict=True))
        shared[w]=dict(shared_sales=n,standard_only=len(standard)-n,gross=sum(x['gross'] for x in higher),
               standard_capital=standard[n-1]['realized'],higher_capital=higher[-1]['realized'],
               through=higher[-1]['exit'],standard_only_net=sum(x['net'] for x in standard[n:]),
               first_diverging_monday=None if len(standard)==n else min(x['entry'] for x in standard[n:]))
    reference=dict(scope='PIP-176 public historical data, integer millionths USD',source_sha256=hashes,
            script_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),venue_reference_usdt=minimum,
            periods={w:{f:report[w,f] for f in CHARGES} for w in DATES},keep_common=shared,verified=dict(checked))
    save('Points.csv',points.getvalue().encode())
    save('Reference.json',(json.dumps(reference,indent=2,sort_keys=True)+'\n').encode())
    print('Verified',dict(checked))
    print(shared)

if __name__=='__main__':
    main()
