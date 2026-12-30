"""Compare PIP-182 admissions and exits to independent calendars and capacity bounds."""
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parent))
from panel import D,HERE,LEAD,WINDOWS,load,h,need,read,save
from capacity import schedule,deterministic,MODES
from constraint import BOUNDS
from funded import WITNESS,CASES
from fractions import Fraction
from datetime import date
from itertools import combinations
from collections import Counter,defaultdict
import json
import csv

LEAD_SEAL='ea7e7dc869f3cc1d7d852cf6c985ac242240f4a4938c216560b19fa56758fafb'
CHALLENGE='0f948bbf3ed60c636dd6ea3339ed79d770fe9be77175294f79ab6069ebf44b1c'
FUNDED='3b92654caaa5cebb2ad7405f06dce0d8a21fb24255b94eb9060262b2b73faa7a'

def read_results():
    seal=json.loads(read(LEAD/'Computed.json',LEAD_SEAL))
    file={k:read(LEAD/k,v) for k,v in seal['files'].items()}
    lock=json.loads(read(LEAD/'Freeze.json',seal['freeze']))
    read(LEAD/'replay.py',lock['method'])
    outputs={}
    for key,kind in (('Accounts.json','summary'),('Decisions.csv','reviews'),('Sales.csv','sales'),('Declined.csv','refused')):
        rows=json.loads(file[key]) if kind=='summary' else list(csv.DictReader(file[key].decode().splitlines()))
        for row in rows:
            if row['mode'] not in MODES:
                continue
            group='earlier' if row['window']=='early' else row['window']
            target=outputs.setdefault((group,row['mode'],row['cost']),defaultdict(list))
            target[kind].append(row)
    need(len(outputs)==12)
    return outputs

def verify():
    px,_=load()
    histories=read_results()
    bounds=json.loads(read(HERE/'Bounds.json',BOUNDS))
    funded=json.loads(read(HERE/'Funded.json',FUNDED))
    tests=json.loads(read(HERE/'Challenge.json',CHALLENGE))
    read(HERE/'Witness.json',WITNESS)
    need(tests['seal']==LEAD_SEAL and funded['witness']==WITNESS)
    checked=dict(method=h(HERE/'reconcile.py'),lead=LEAD_SEAL,funded=FUNDED,bounds=BOUNDS,
                 synthetic=CHALLENGE,total_tests=tests['total'],accounts={},paired={},zero_returns={})
    entries={}
    for (window,rule,cost),record in sorted(histories.items()):
        key=window+'/'+rule
        full=key+'/'+cost
        summary,=record['summary']
        votes,offers,reasons=schedule(px,*WINDOWS[window],rule)
        candidates={(t,lot.ticker):lot for t,lots in offers.items() for lot in lots}
        price_ceiling=bounds['capacity'][key]
        cash_ceiling=funded['limits'][full]['count']
        need(summary['sales']<=cash_ceiling<=price_ceiling['max_sales'])
        need(summary['ceiling_names']==price_ceiling['qualified_ticker_dates']==len(candidates))
        need(summary['ceiling_slots']==3*len(votes))
        need([r['date'] for r in record['reviews']]==list(map(str,votes)))
        review_counts=Counter()
        buys=[]
        denials=[]
        for row in record['reviews']:
            t=date.fromisoformat(row['date'])
            rec=votes[t]
            need(row['known_close']==str(t-2*D) and row['prior_close']==str(t-30*D))
            need(Fraction(row['mean'])==rec['hurdle'] and int(row['positive'])==rec['breadth'])
            need(row['ranked'].split()==rec['order'] and row['eligible'].split()==rec['entry'])
            need(row['top3'].split()==[s for s in rec['order'] if rec['change'][s]>0][:3])
            if len(row['top3'].split())<3:
                review_counts['under_three_positive']+=1
            for s,v in rec['change'].items():
                if v==0:
                    checked['zero_returns'][str(t)]=s
            retained=set(row['retained'].split())
            before=set(row['before'].split())
            disposed=set(row['opening_stops'].split()+row['rule_sales'].split())
            need(retained==before-disposed and retained<=rec['stay'])
            need(set(row['below_five'].split())==retained-set(rec['order'][:5]))
            if rec['breadth']<6:
                need(not row['bought'] and not row['requests'])
                if retained:
                    review_counts['hold_despite_thin_market']+=1
            new=row['bought'].split()
            failed=row['denied'].split()
            need(not set(new)&(disposed|retained) and len(new)+len(retained)<=3)
            need([s for s in rec['entry'] if s in new]==new)
            need(retained|set(new)==set(row['open_after'].split()))
            buys.extend((t,s) for s in new)
            denials.extend((t,s) for s in failed)
        need(denials==[(date.fromisoformat(q['date']),q['ticker']) for q in record['refused']])
        need(len(buys)==len(set(buys))==len(record['sales'])==summary['sales'])
        need(len(denials)==summary['rejected'])
        bp,fee=CASES[cost]
        for q in record['refused']:
            need(620_000+2*fee>min(820_000,int(q['free']),int(q['settled'])//10))
        if not denials:
            need(buys==deterministic(offers))
        entries[window,cost,rule]=set(buys)
        sold=[]
        order=[]
        money=0
        for row in record['sales']:
            s=row['ticker']
            t=date.fromisoformat(row['entry'])
            x=date.fromisoformat(row['exit'])
            sold.append((t,s))
            lot=candidates[t,s]
            phase=reasons[t,s]
            need(x==lot.exit and row['reason'] in {
                'low':('stop',),'opening':('gap',),'terminal':('end',),
                'weekly':('rank','nonpositive','benchmark')}[phase])
            order.append((x,('opening','weekly','low','terminal').index(phase),s))
            entry=px[s][t].o
            exit_price=px[s][x].o if lot.at_open else px[s][x].c if phase=='terminal' else Fraction(17*entry,20)
            need(entry==int(row['entry_ticks']) and exit_price==Fraction(int(row['exit_ticks_num']),int(row['exit_ticks_den'])))
            net=int(620_000*Fraction(exit_price,entry)*Fraction(10_000-bp,10_000)**2)-620_000-2*fee
            need(net==int(row['net']))
            money+=net
        need(set(sold)==set(buys) and order==sorted(order) and money==summary['net'])
        checked['accounts'][full]=dict(reviews=len(votes),sales=len(sold),rejected=len(denials),
            net=money,without_funding_gate=len(deterministic(offers)),structural_max=price_ceiling['max_sales'],
            with_funding_max=cash_ceiling,**review_counts)
    for period in WINDOWS:
        for case in CASES:
            for u,v in combinations(MODES,2):
                a=entries[period,case,u]
                b=entries[period,case,v]
                checked['paired']['/'.join((period,case,u,v))]=dict(
                    shared_ticker_date=len(a&b),first_only=len(a-b),second_only=len(b-a))
    checked['active_ledger_rows']={field:sum(len(v[field]) for v in histories.values())
                                    for field in ('reviews','sales','refused')}
    return checked

if __name__=='__main__':
    result=verify()
    print(save('Agreement.json',result))
    print(result['active_ledger_rows'],result['zero_returns'],result['paired'])
