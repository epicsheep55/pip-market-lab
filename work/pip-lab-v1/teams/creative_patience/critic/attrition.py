"""Post-result diagnostic. Analyze the first order denial using independent per-asset schedules."""
import sys
from pathlib import Path
from collections import Counter,defaultdict
from itertools import combinations
import csv
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
import oracle as o
from fixtures import ROOT, START, STAKE, COSTS, NAMES, price, hashfile, save


def equal(row,**mapping):
    for k,v in mapping.items():
        assert str(v)==str(row[k]),(k,v,row)


def independent_asset(ticker,quotes,days,mode,cost):
    entry=next(t for t in days if t.weekday()==0)
    end=days[-1]
    result=[]
    while entry<=end:
        sale,priority,px=o.earliest(quotes,entry,end,mode)
        money=price(quotes[entry][0],px,cost)
        assert priority==3 or money['net']<0
        result.append(dict(ticker=ticker,start=entry,exit=sale,phase=priority,
                           purchase=len(result)+1,**money))
        if mode!='Wait' or priority==3:
            break
        entry=o.next_first(o.next_first(sale))
    return result


def cut(unconstrained,last,cost):
    debit=STAKE+COSTS[cost][1]
    accepted=[]
    first_blocked={}
    # A refused entry cannot be revived by less than a 10% budget fraction,
    # and no gain can settle before the terminal close.
    for z in sorted(unconstrained,key=lambda x:(x['start'],x['ticker'])):
        t=z['start']
        if z['ticker'] in first_blocked:
            continue
        sold=[x for x in accepted if x['exit']<t or x['exit']==t and x['phase']==0]
        capital=START+sum(x['net'] for x in sold)
        active=len(accepted)-len(sold)
        assert active<=2
        if capital>=10*debit:
            assert capital-active*debit>=debit and not first_blocked
            accepted.append(z)
        else:
            first_blocked[z['ticker']]=t
    refusals=[]
    for n,t in first_blocked.items():
        first=t
        while t<=last:
            sold=[x for x in accepted if x['exit']<t or x['exit']==t and x['phase']==0]
            capital=START+sum(x['net'] for x in sold)
            assert capital<10*debit
            free=capital-(len(accepted)-len(sold))*debit
            refusals.append(dict(ticker=n,date=str(t),eligible=str(first),settled=capital,free=free,
                                  status='budget',limit=min(820000,capital//10,free),debit=debit))
            t=o.next_first(t)
    return (sorted(accepted,key=lambda x:(x['exit'],x['phase'],x['ticker'])),
            sorted(refusals,key=lambda x:(x['date'],x['ticker'])))


def event_key(x):
    return tuple(x[k] for k in ['window','cost','mode','basket'])


def inspect():
    assert sys.version_info[:2]==(3,12) and __debug__
    panel=o.checksources()
    accounts={event_key(x):x for x in o.table(ROOT/'Accounts.csv')}
    groups=defaultdict(list)
    declined=defaultdict(list)
    for x in o.table(ROOT/'Sales.csv'):
        groups[event_key(x)].append(x)
    for x in o.table(ROOT/'Denied.csv'):
        declined[event_key(x)].append(x)
    assert len(accounts)==2640
    pre={tuple(x[k] for k in ('window','cost','mode')):x['final']
         for x in o.text(o.OLD/'Accounts.json') if not x['excluded']}
    fixed={(x['window'],x['cost'],x['mode']):x for x in o.text(HERE/'Independent.json')}
    pairs={(r['window'],r['cost'],r['basket']):r for r in o.table(ROOT/'Paired.csv')}
    annual=o.table(ROOT/'Years.csv')
    assets=o.table(ROOT/'Assets.csv')
    omitted=o.table(ROOT/'Omissions.csv')
    contributions={(r['window'],r['cost'],r['ticker']):r for r in o.table(ROOT/'Contribution.csv')}
    assert len(pairs)==880 and len(annual)==42 and len(assets)==36 and len(omitted)==12
    for row in annual:
        ref=fixed[(row['window'],row['cost'],row['mode'])]
        y=row['year']
        historical=[k for k in ref['sale_year'] if k<=y]
        marked=START+sum(ref['change_year'][k] for k in historical)
        booked=START+sum(ref['sale_year'][k] for k in historical)
        equal(row,realized=ref['sale_year'][y],value=ref['change_year'][y],equity_end=marked,
              settled_end=booked,closing_marks=marked-booked)
    for row in omitted:
        ref=fixed[(row['window'],row['cost'],row['mode'])]
        equal(row,**ref['without_asset'])
    diagnostics=[]
    counts=[]
    calendars=[]
    for window,days in o.PERIODS.items():
        for cost in COSTS:
            plans={(mode,n):independent_asset(n,panel[n],days,mode,cost) for n in o.ALL
                   for mode in ('Wait','Once','Hold')}
            changes=defaultdict(list)
            with_budget=0
            without_funds=0
            hold_better=0
            tie=[]
            how_many=0
            for basket in combinations(o.ALL,3):
                key='+'.join(basket)
                totals={}
                net_by_name={}
                for mode in ('Wait','Once','Hold'):
                    k=(window,cost,mode,key)
                    all_lots=[x for n in basket for x in plans[mode,n]]
                    accepted,refused=cut(all_lots,days[-1],cost)
                    net=sum(x['net'] for x in accepted)
                    totals[mode]=net+START
                    by_coin={n:sum(x['net'] for x in accepted if x['ticker']==n) for n in basket}
                    net_by_name[mode]=by_coin
                    equal(accounts[k],final=START+net,net=net,sales=len(accepted),rejected=len(refused),
                          costs=sum(x['costs'] for x in accepted),stops=sum(x['phase']!=3 for x in accepted),
                          repeat_net=sum(x['net'] for x in accepted if x['purchase']>1),
                          without_best=net-max([0]+[x['net'] for x in accepted]))
                    for a,b in zip(groups[k],accepted,strict=True):
                        equal(a,entry=b['start'],exit=b['exit'],ticker=b['ticker'],purchase=b['purchase'],
                              net=b['net'],costs=b['costs'],credit=b['credit'],reason={0:'gap',2:'stop',3:'end'}[b['phase']])
                    for a,b in zip(declined[k],refused,strict=True):
                        equal(a,**b)
                    if basket==NAMES:
                        for n in basket:
                            row,=[r for r in assets if (r['window'],r['cost'],r['mode'],r['ticker'])==(window,cost,mode,n)]
                            chosen=[b for b in accepted if b['ticker']==n]
                            first=chosen[0]['net']
                            equal(row,net=by_coin[n],net_excluding=net-by_coin[n],sales=len(chosen),
                                  stops=sum(b['phase']!=3 for b in chosen),first_net=first,repeat_net=by_coin[n]-first)
                    if refused:
                        assert mode=='Wait'
                        locked=refused[0]['date']
                        assert max(str(x['start']) for x in accepted)<locked
                        assert all(int(x['free'])>=int(x['debit']) for x in refused)
                        with_budget+=1
                        how_many+=len(refused)
                        without_funds+=int(not any(x['phase']==3 for x in accepted))
                        diagnostics.append(dict(window=window,cost=cost,basket=key,first_refusal=locked,
                                          first_settled=refused[0]['settled'],first_free=refused[0]['free'],
                                          required_settled=10*refused[0]['debit'],refusals=len(refused),
                                          last_sale=max(str(x['exit']) for x in accepted),
                                          names_at_terminal_close=sum(x['phase']==3 for x in accepted)))
                for n in basket:
                    changes[n].append(net_by_name['Wait'][n]-net_by_name['Hold'][n])
                wait,once,hold=totals['Wait'],totals['Once'],totals['Hold']
                keep,replace=(pre[(window,cost,n)] for n in ('Keep','Replace'))
                p=pairs[(window,cost,key)]
                equal(p,wait=wait,once=once,hold=hold,keep=keep,replace=replace,
                      vs_hold=wait-hold,vs_once=wait-once,vs_keep=wait-keep,vs_replace=wait-replace,
                      all_comparisons_passed=int(wait>max(keep,once,hold,START)))
                hold_better+=int(hold>wait)
                if hold==wait:
                    tie.append(key)
            for ticker,diffs in changes.items():
                equal(contributions[window,cost,ticker],baskets=55,better=sum(v>0 for v in diffs),
                      worse=sum(v<0 for v in diffs),equal=diffs.count(0),min_delta=min(diffs),max_delta=max(diffs))
            counts.append(dict(window=window,cost=cost,accounts_blocked=with_budget,refused_attempts=how_many,
                         no_final_open_lots=without_funds,hold_beats_wait=hold_better,
                         equal_baskets=tie,any_positive_asset=[n for n,v in changes.items() if max(v)>0]))
    path=HERE/'RefusalHistory.csv'
    if path.exists():
        assert o.table(path)==[{k:str(v) for k,v in x.items()} for x in diagnostics]
    else:
        with path.open('x',encoding='utf-8',newline='') as f:
            w=csv.DictWriter(f,fieldnames=list(diagnostics[0]),lineterminator='\n')
            w.writeheader()
            w.writerows(diagnostics)
    receipt=dict(counts=counts,accounts=len(accounts),sales=sum(map(len,groups.values())),
                 refusals=sum(map(len,declined.values())),windows=len(annual),assets=len(assets),
                 paired=len(pairs),omissions=len(omitted),contribution=len(contributions),
                 sha256={k:hashfile(HERE/k) for k in ['attrition.py','Challenge.json','RefusalHistory.csv',
                   '../Omissions.csv','../Assets.csv','../Contribution.csv','../Paired.csv','../Years.csv']})
    save('Attrition.json',receipt)
    print(counts)


if __name__=='__main__':
    inspect()
