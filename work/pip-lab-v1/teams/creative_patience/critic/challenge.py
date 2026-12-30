"""PIP-178 adverse checks for the sealed implementation and fixed-basket evidence."""
from pathlib import Path
import sys
import csv
import tempfile
from datetime import date
from collections import Counter
HERE=Path(__file__).resolve().parent
sys.path[:0]=[str(HERE),str(HERE.parent)]
import oracle as o
import replay as lead
from fixtures import ROOT, OLD, NAMES, START, STAKE, COSTS, days, price, hashfile, save


def match(row,values):
    for k,v in values.items():
        assert str(row[k])==str(v),(k,v,row)


def compare(c,dates,panel,cost,mode,enforce=False,history=False):
    acct,sales,denied,daily,orders=c
    a,s,r,d,b=o.independent(panel,dates,mode,cost,enforce)
    debit=STAKE+COSTS[cost][1]
    match(acct,{k:a[k] for k in ('final','sales','net','costs','rejected','drawdown_pct','without_best',
                                 'stops','lot_days','held_days','repeat_net')})
    match(acct,dict(credits=a['credit'],gaps=a['gap'],worse_gaps=a['worse'],closing_lot_days=a['at_close'],
                    gross=sum(x['gross'] for x in s),missing=0,unpriced_exits=0,open_final=0,
                    active_closes=sum(x['held']>0 for x in d),wins=sum(x['net']>0 for x in s),
                    debits=debit*len(s),peak=max(x['high'] for x in d),
                    worst_usd_micro=max(x['draw'] for x in d),days=len(d),
                    min_free=min([START]+[x['cash'] for x in b]),max_positions=max(x['positions'] for x in d),
                    below_min_buys=len(s),below_min_sales=sum(x['gross']+STAKE<5000000 for x in s),
                    rejected_days=len({x['date'] for x in r}),repeated=sum(x['occurrence']>1 for x in s),
                    without_year=a['net']-max([0,*a['sale_year'].values()]),
                    without_top_name=a['net']-max([0,*a['by_asset'].values()])))
    for actual,expected in zip(sales,s,strict=True):
        match(actual,{k:v for k,v in expected.items() if k not in ('worse','occurrence')})
        eligible=''
        if mode=='Wait' and expected['reason']!='end':
            eligible=str(o.next_first(o.next_first(o.DATEKEY(expected['exit']))))
        match(actual,dict(worse_open=expected['worse'],purchase=expected['occurrence'],next_eligible=eligible))
    for actual,expected in zip(daily,d,strict=True):
        match(actual,{k:v for k,v in expected.items() if k not in ('positions','held')})
        match(actual,dict(positions=expected['held'],before_low=expected['positions'],reserved=debit*expected['held']))
        names=sorted(x['ticker'] for x in s if x['entry']<=expected['date']<x['exit'])
        assert actual['holdings']=='+'.join(names)
    for actual,expected in zip(denied,r,strict=True):
        match(actual,expected)
        assert actual['status']==('minimum' if enforce else 'budget')
    accepted=[z for z in orders if z['status']=='accepted']
    for actual,expected in zip(accepted,b,strict=True):
        match(actual,dict(date=expected['date'],ticker=expected['ticker'],
                          free=expected['cash']+debit,settled=expected['settled'],debit=debit))
    assert len(orders)==len(s)+len(r)
    for actual in orders:
        assert int(actual['limit'])==min(int(actual['free']),int(actual['settled'])//10,820000)
    if history:
        assert a['without_year']==int(acct['without_year'])
    return dict(days=len(d),sales=len(s),rejected=len(r),net=a['net'],ending=a['final'])


def synthetic():
    out=[]
    for s in o.fixture_check():
        dates,panel=o.make(s)
        native={n:{t:lead.Bar(*p) for t,p in prices.items()} for n,prices in panel.items()}
        got=lead.run(native,dates,NAMES,'test',s['cost'],s['mode'],o.MINIMUM,enforce=s['enforce'])
        result=compare(got,dates,panel,s['cost'],s['mode'],s['enforce'])
        out.append(dict(case=s['name'],cost=s['cost'],**result))
    return out


def boundary_tests():
    calendar=days('2019-11-01','2026-11-30')
    for d in calendar:
        assert lead.next_allowed(d)==o.next_first(o.next_first(d))
    count=0
    for fixed in [3100,6200,99999,100000,100001]:
        debit=STAKE+2*fixed
        for free in [debit-1,debit,debit+1,START]:
            for settled in [debit*10-1,debit*10,debit*10+1,START,10000000]:
                assert lead.affordable(free,settled,fixed)==(free>=debit and settled>=debit*10 and debit<=820000)
                count+=1
    return {'calendar_days':len(calendar),'budget_examples':count}


def invalid():
    rejected=[]
    def reject(name,fn):
        try:
            fn()
        except ValueError:
            rejected.append(name)
        else:
            raise AssertionError('Missing rejection '+name)
    fixture=o.fixture_check()[0]
    ds,p=o.make(fixture)
    native={n:{t:lead.Bar(*q) for t,q in prices.items()} for n,prices in p.items()}
    def call(names=NAMES,dates=ds,quotes=native):
        return lead.run(quotes,dates,names,'fixture','standard','Wait',o.MINIMUM)
    reject('nonconsecutive_calendar',lambda:call(dates=ds[:3]+ds[4:]))
    reject('duplicate_calendar_date',lambda:call(dates=ds[:3]+ds[2:]))
    reject('duplicate_name',lambda:call(names=('BTC','BTC','ETH')))
    reject('unsorted_names',lambda:call(names=NAMES[::-1]))
    reject('fewer_names',lambda:call(names=NAMES[:2]))
    for i,name in ((0,'missing_entry'),(1,'missing_active_day'),(30,'missing_gap'),(-1,'missing_terminal_close')):
        bad={n:dict(prices) for n,prices in native.items()}
        del bad['BTC'][ds[i]]
        reject(name,lambda:call(quotes=bad))
    raw=[]
    for source in ['prices','support']:
        with (OLD/source/'BTC.csv').open(encoding='utf-8',newline='') as f:
            raw.append(list(csv.reader(f))[:11])
    dates=days('2019-11-01','2019-11-10')
    with tempfile.TemporaryDirectory(dir=HERE) as tmp:
        def read(pair):
            names=[]
            for i,data in enumerate(pair):
                p=Path(tmp)/f'sample{i}.csv'
                names.append(p)
                with p.open('w',encoding='utf-8',newline='') as f:
                    csv.writer(f).writerows(data)
            return lead.read_pair('BTC',*names,dates)
        assert len(read(raw))==10
        for i in [0,1]:
            for name,part in [('no_header',raw[i][1:]),('missing_day',raw[i][:3]+raw[i][4:]),
                              ('duplicate_day',raw[i][:4]+raw[i][3:]),('missing_last',raw[i][:-1]),
                              ('wrong_order',raw[i][:3]+raw[i][3:5][::-1]+raw[i][5:])]:
                pair=raw[:]
                pair[i]=part
                reject(f'{name}_{i}',lambda:read(pair))
        for i,k,x,name in [(0,0,'2023-10-01','date'),(0,1,'0','zero_open'),(0,2,'1','high_limit'),
                           (0,3,'-1','negative_low'),(0,4,'Infinity','inf_close'),(0,4,'NaN','nan_close'),
                           (0,1,'10000.000000001','subtick'),(1,0,'0','time'),(1,1,'0','empty_volume'),
                           (1,1,'NaN','nan_volume'),(1,2,'0','end_time'),(1,3,'0','no_trades'),
                           (1,3,'0.1','partial_trade')]:
            pair=[[r[:] for r in tab] for tab in raw]
            pair[i][2][k]=x
            reject(name,lambda:read(pair))
    return rejected


def check_published():
    prices=o.checksources()
    assert o.history(prices)==o.text(HERE/'Independent.json')
    panel,minima=lead.inputs()
    assert all(panel[n]==prices[n] for n in o.ALL)
    assert all(minima[n]==o.MINIMUM[n] for n in NAMES)
    fixed='+'.join(NAMES)
    names=['Accounts','Sales','Denied','Daily','Orders','Screen','ScreenOrders']
    files={n:[r for r in o.table(ROOT/(n+'.csv')) if r['basket']==fixed] for n in names}
    prior_days=[r for r in o.table(OLD/'Daily.csv') if r['mode']=='Hold' and not r['excluded']]
    prior_sales=[r for r in o.table(OLD/'Sales.csv') if r['mode']=='Hold' and not r['excluded']]
    out=[]
    for window,ds in o.PERIODS.items():
        for cost in COSTS:
            for mode in ('Wait','Once','Hold'):
                def choose(rows):
                    return [x for x in rows if x['window']==window and x['cost']==cost and x['mode']==mode]
                acct,=choose(files['Accounts'])
                sales,denied,daily,orders=[choose(files[n]) for n in names[1:5]]
                got=(acct,sales,denied,daily,orders)
                values=compare(got,ds,prices,cost,mode,history=True)
                if mode=='Hold':
                    for a,b in zip(daily,choose(prior_days),strict=True):
                        match(a,{k:b[k] for k in b.keys()&a.keys()})
                    for a,b in zip(sales,choose(prior_sales),strict=True):
                        match(a,{k:b[k] for k in b.keys()&a.keys()})
                screen,=choose(files['Screen'])
                events=choose(files['ScreenOrders'])
                z,_,expected_rejections,_,_=o.independent(prices,ds,mode,cost,enforce=True)
                match(screen,dict(final=START,sales=0,rejected=z['rejected']))
                for actual,expected in zip(events,expected_rejections,strict=True):
                    match(actual,dict(**expected,status='minimum',minimum=5000000))
                out.append(dict(window=window,cost=cost,mode=mode,**values))
    return dict(rows={k:len(t) for k,t in files.items()},prior_hold_days=len(prior_days),
                prior_hold_sales=len(prior_sales),results=out)


def annual_sensitivity():
    # Preserve the original positive-only definition and show two distinct interpretations.
    key=lambda x:tuple(x[f] for f in ('window','cost','mode','basket'))
    paths=o.table(ROOT/'Accounts.csv')
    sums={key(x):Counter() for x in paths}
    for sale in o.table(ROOT/'Sales.csv'):
        sums[key(sale)][sale['exit'][:4]]+=int(sale['net'])
    summary=[]
    for path in paths:
        window,cost,mode,basket=key(path)
        sales=sums[key(path)]
        net=int(path['net'])
        assert sum(sales.values())==net
        best_year=max(sales[str(y)] for y in (range(2020,2024) if window=='early' else range(2024,2027)))
        best_active=max(sales.values())
        published=int(path['without_year'])
        assert published==net-max(0,best_year)
        summary.append(dict(window=window,cost=cost,mode=mode,basket=basket,net=net,
                            published_without_positive_year=published,
                            without_highest_calendar_year=net-best_year,
                            without_highest_year_with_sales=net-best_active,
                            calendar_diff=int(published!=net-best_year),selling_diff=int(published!=net-best_active)))
    output=HERE/'YearCheck.csv'
    if output.exists():
        assert [{k:str(v) for k,v in row.items()} for row in summary]==o.table(output)
    else:
        with output.open('x',encoding='utf-8',newline='') as f:
            w=csv.DictWriter(f,fieldnames=list(summary[0]),lineterminator='\n')
            w.writeheader()
            w.writerows(summary)
    return {k:dict(total=sum(r[k] for r in summary),
                   fixed=sum(r[k] for r in summary if r['basket']=='+'.join(NAMES)),
                   fixed_wait=sum(r[k] for r in summary if r['basket']=='+'.join(NAMES) and r['mode']=='Wait'))
            for k in ('calendar_diff','selling_diff')}


if __name__=='__main__':
    assert sys.version_info[:2]==(3,12) and __debug__
    assert hashfile(ROOT/'replay.py')==o.text(ROOT/'Methods.json')['source']
    synthetic_rows=synthetic()
    boundaries=boundary_tests()
    rejected=invalid()
    print(len(synthetic_rows),'synthetic cases',boundaries,len(rejected),'damaged cases rejected')
    matches=check_published()
    print(matches['rows'])
    years=annual_sensitivity()
    print(years)
    paths=['challenge.py','oracle.py','Independent.json','YearCheck.csv','FixtureReceipt.json',
           '../Methods.json','../replay.py','../Accounts.csv','../Sales.csv','../Denied.csv','../Daily.csv',
           '../Orders.csv','../Screen.csv','../ScreenOrders.csv']
    save('Challenge.json',dict(units='integer microdollars',task='PIP-178',synthetic=synthetic_rows,
             boundaries=boundaries,rejected=rejected,fixed=matches,annual=years,
             sha256={name:hashfile(HERE/name) for name in paths}))
