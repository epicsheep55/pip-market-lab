"""Check leg-by-leg liquidity, repeated comparisons, and all three agreed report files."""
from collections import Counter
import csv
import io
import json
import math
from history import HERE, H, FEES, MONTHS, EDGES, check, digest, render, read, label
from ledger import FIELDS

MONTHLY=('month','opening','buys','n','net','end','debits','credits','cash_end','open_cost')
HORIZON=('n','wins','stops','gross','fixed','proportional','debits','credits','draw','minimum',
         'maximum','first_block','net','end','sol','best','best_decision','no_best_net',
         'no_best_n','no_best_block','four','ten','negative','positive')
NAMES=('Paths.json','Monthly.csv','Accounts.csv')


def shape(paths):
    check(set(paths)=={m+'|'+q for m in ('moving','flat') for q in FEES},'expected six accounts')
    for k,path in paths.items():
        check(path.keys()=={'trades','monthly','year','full'},'unexpected account fields')
        check(all(len(v)==len(FIELDS) for v in path['trades']),'wrong trade array')
        check(all(set(v)==set(MONTHLY) for v in path['monthly']),'wrong monthly fields')
        check(all(set(path[h])==set(HORIZON) for h in ('year','full')),'wrong horizon fields')


def trace_clock(schedule,key,account,init,flat,omit=None):
    # Check funds against a chronological cash stream. The credit is only spendable on a later decision.
    mode,rate=key.split('|')
    ppm,fee=FEES[rate]
    start=init
    free=init
    rows=iter(account['trades'])
    armed=None
    totals=[]
    peak=init
    checks=Counter()
    for event in schedule:
        d=event['decision']
        if d==omit:
            continue
        check(not armed and free==start,'new trade before settlement')
        planned=flat if mode=='flat' else start*31//4_000_000*10_000
        needed=planned+2*fee
        if planned<420_000 or needed>free or 10*needed>start or (mode=='flat' and needed>4_100_000_000):
            check(account['first_block']==d,'unreported rejection')
            check(next(rows,None) is None,'after failed funding')
            return totals,checks
        stored=next(rows)
        decision,symbol,entry,sale,reason,hx,opening,amt,debit,credit,gross,net,ending=stored
        check((decision,symbol,entry,sale,reason,hx)==(d,event['symbol'],d+H,event['observed'],
              event['kind'],event['ratio'].hex()),'archived timing or ratio changed')
        check(opening==start and planned==amt and debit==amt+fee,'cash request')
        free-=debit
        armed=amt
        check(free>=fee,'missing reserved fee')
        px=float.fromhex(hx)
        fraction=(10_000-ppm//100)/10_000
        check(credit==int((amt*fraction**2)*px)-fee and gross==int(amt*px)-amt,'leg credit')
        free+=credit
        armed=None
        check(free==ending and free-start==net,'sale settlement')
        totals.append([d,start,amt,free,free-start])
        start=free
        peak=max(peak,free)
        checks['draw']=max(checks['draw'],peak-free)
        checks['sales']+=1
    check(account['first_block'] is None and next(rows,None) is None,'inconsistent funded prefix')
    return totals,checks


def audit(source,paths,details,init,flat):
    shape(paths)
    report={}
    for key,path in paths.items():
        checks={}
        cash=init
        closed=init
        fee=FEES[key.split('|')[1]][1]
        for month,supplement in zip(path['monthly'],details[key]['cash_movements'],strict=True):
            check(closed==month['opening'],'monthly reset')
            cash+=month['credits']-month['debits']
            closed+=month['net']
            check(closed==cash+month['open_cost']==month['end'] and cash==month['cash_end'],
                  'month cash transfer mismatch')
            check(cash-supplement['reserve']==supplement['free'],'residual fee reserve')
        for horizon,t in (('year',EDGES[3]),('full',EDGES[4])):
            main=path[horizon]
            info=details[key][horizon]
            trades=[r for r in path['trades'] if r[3]<t]
            events=[r for r in source['events'] if r['decision']<t]
            trace,receipts=trace_clock(events,key,dict(trades=trades,first_block=main['first_block']),init,flat)
            check(main['draw']==receipts['draw'] and main['n']==len(trace),'prefix draw or count')
            check(main['sol']==info['sol']['net'] and info['sol']['entry']==EDGES[1]+H
                  and info['sol']['sale']==t-H,'passive horizon')
            checks[horizon]={'sales':len(trace),'receipts_sha256':digest(render(trace))}
            if main['first_block'] is not None:
                check(main['net'] is None and main['end'] is None,'blocked total')
                continue
            check(main['net']==sum(t[-1] for t in trace)==main['end']-init,'net result')
            revised,_=trace_clock(events,key,dict(trades=info['no_best'],first_block=main['no_best_block']),
                                  init,flat,main['best_decision'])
            check(len(revised)==main['no_best_n'],'omission count')
            if main['no_best_block'] is None:
                check(main['no_best_net']==sum(t[-1] for t in revised),'omission proceeds')
            checks[horizon].update(revised=len(revised),revised_sha256=digest(render(revised)))
        report[key]=checks
    return report


def expected_csv(paths):
    monthly={}
    accounts={}
    for key,data in paths.items():
        case,rate=key.split('|')
        for row in data['monthly']:
            monthly[case,rate,row['month']]=dict(case=case,rate=rate,**row)
        for horizon in ('year','full'):
            accounts[case,rate,horizon]=dict(case=case,rate=rate,horizon=horizon,**data[horizon])
    return {'Monthly.csv':(monthly,'month'),'Accounts.csv':(accounts,'horizon')}


def compare_rows(paths,files):
    full=json.loads(files['Paths.json'])
    shape(full)
    for key,account in paths.items():
        for field,value in account.items():
            check(render(value)==render(full[key][field]),('path mismatch',key,field))
    counts={}
    for name,(expected,idx) in expected_csv(paths).items():
        counts[name]=len(expected)
        rows=csv.DictReader(io.StringIO(files[name].decode('utf-8-sig')))
        check(len(rows.fieldnames)==len(set(rows.fieldnames)),'duplicate header')
        for r in rows:
            k=r['case'],r['rate'],r[idx]
            check(k in expected,('unexpected or duplicate record',name,k))
            want={q:'' if v is None else str(v) for q,v in expected.pop(k).items()}
            check(r==want,(name,k,sorted(q for q in r.keys()|want.keys() if r.get(q)!=want.get(q))))
        check(not expected,('missing records',name))
    counts.update(paths=len(paths),sales=sum(len(path['trades']) for path in paths.values()),
                  trade_fields=sum(len(path['trades'])*len(FIELDS) for path in paths.values()),
                  monthly_fields=counts['Monthly.csv']*len(MONTHLY),
                  horizon_fields=counts['Accounts.csv']*len(HORIZON))
    return counts


def synthetic_comparison(paths):
    files={'Paths.json':render(paths)}
    for name,(rows,_key) in expected_csv(paths).items():
        f=io.StringIO()
        writer=csv.DictWriter(f,fieldnames=list(next(iter(rows.values())).keys()))
        writer.writeheader()
        writer.writerows(rows.values())
        files[name]=f.getvalue().encode()
    return compare_rows(paths,files)


def primary(paths,receipt):
    main=json.loads(read(HERE.parent/'Computed.json',receipt))
    files={name:read(HERE.parent/name,main['files'][name]) for name in NAMES}
    return compare_rows(paths,files),{name:digest(raw) for name,raw in files.items()}
