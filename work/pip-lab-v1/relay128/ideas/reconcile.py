"""Publish only independently verified matched-feed precommitted 24/72-hour accounts."""
from collections import Counter, defaultdict
from datetime import datetime, timedelta
from decimal import Decimal as D, getcontext
from itertools import product
from pathlib import Path
import json
import runpy
import sys

getcontext().prec = 50
HERE = Path(__file__).resolve().parent
shared = runpy.run_path(str(HERE/'freeze.py'))
sha, read, save, pack, freeze, SOURCE = [shared[n] for n in ('sha','read','save','pack','freeze','SOURCE')]
SEAL='6443678cfe5c03f5f85f80056efd5356346b5a98a60b4305cdf54a0bedd266dc'
MAIN='34dcae56ba9e06e6d2c0164f3f47428c5694a9a072d54e439e62ddbef97dc4b8'
OTHER='4efbf3bfff14bcbbff520f526924a7c8675a4dc18b7a6302e7020ac43da2c72d'
CASES,OLD,HOUR,END,grouped,key,load,stamp,iso=(shared[n] for n in
    ('CASES','OLD','H','END','grouped','key','load','stamp','iso'))
FIELDS = {
    'Accounts': 'sales cash passive no_best no_asset top missing unresolved control positive stops gross cost drawdown',
    'Reviews': 'decision symbol status',
    'Sales': 'decision symbol entry exit reason units buy sell debit credit net gross settled cap',
}
TEXT = {'top','symbol','status','decision','entry','exit','reason'}


def checked(table):
    primary = grouped(HERE/'retest',table)
    other = grouped(HERE/'critic',table)
    for k in CASES:
        assert primary[k].keys()==other[k].keys(),(k,table,sorted(primary[k].keys()^other[k].keys())[:3])
        for t, row in primary[k].items():
            for field in FIELDS[table].split():
                left,right = row[field],other[k][t][field]
                assert (left==right if field in TEXT else D(left)==D(right)),(k,t,table,field,left,right)
    return primary


def maxima(records):
    n = Counter()
    debits = Counter()
    for r in records.values():
        n[r['symbol']]+=1
        debits[r['symbol']]+=D(r['debit'])
    return dict(max_count=max(n.values(),default=0),count=n.total(),max_debit=format(max(debits.values(),default=D(0)),'f'),
                debit=format(debits.total(),'f'))


def validate(rules,coin,qty,p):
    r=rules[coin]
    return (p>0 and p%D(r['tick'])==0 and qty%D(r['step'])==0
            and D(r['minimum'])<=qty<=D(r['maximum'])
            and max(D(r['min_funds']),D(r['quote_min']))<=qty*p<=D(r['quote_max']))


def expected_order(rules,coin,cap,fee,ref):
    tick,step=(D(rules[coin][s]) for s in ['tick','step'])
    offered=ref*D('1.001')
    px=(offered//tick)*tick
    if px<offered:
        px+=tick
    if cap<fee+D('.42')*D('1.001'):
        return None
    qty=((cap-fee)//(px*D('1.001')*step))*step
    stress=(px*D('.85')*D('.999')//tick)*tick
    if qty*px<D('.42') or not validate(rules,coin,qty,px) or not validate(rules,coin,qty,stress):
        return None
    return qty,px,qty*px*D('1.001')+fee


def account(k, plan, tables, old, prices, usages, tape, rules):
    window, feed, micro = k
    fee = D(micro) / 1000000
    new = tables['Accounts'][k]['']
    old_account = old['Accounts'][k]['']
    prior, sales = old['Sales'][k],tables['Sales'][k]
    reviews = tables['Reviews'][k]
    prior_status = old['Reviews'][k]
    assert int(new['missing'])==int(new['unresolved'])==int(old_account['missing'])==int(old_account['unresolved'])==0
    assert D(new['control'])==D(old_account['control']) and D(new['passive'])==D(old_account['passive'])
    sequence = plan[window]
    assert len(sequence)==len(reviews)==len(prior_status)
    numbers = Counter()
    common = 0
    transitions=Counter()
    pending = None
    liquid = peak = D(8)
    gross = best = draw = D(0)
    coin = defaultdict(D)
    reused = Counter()
    for item in sequence + [dict(decision='2026-12-01T00:00Z')]:
        tag = item['decision']
        clock = stamp(tag)
        if pending and stamp(pending['exit']) < clock:
            liquid += D(pending['credit'])
            assert liquid==D(pending['settled'])
            peak = max(peak,liquid)
            draw = max(draw,peak-liquid)
            pending = None
        if clock == END:
            assert pending is None
            break
        review = reviews[tag]
        status = review['status']
        symbol = item[feed]
        hold = item[feed+'_hours']
        assert hold in (24,72) if symbol else hold is None
        assert review['symbol']==symbol
        assert prior_status[tag]['symbol']==symbol
        transitions[prior_status[tag]['status']+'>'+status]+=1
        forced = ('blank' if not symbol else 'busy' if pending else
                  'late' if clock+(1+hold)*HOUR>=END else None)
        if forced:
            assert status==forced and not review['used'] and tag not in usages[k]
        else:
            assert status in ('close','open','bought') and review['used']
            cap=min(liquid/10,D('.62'))
            use=usages[k][tag]
            assert cap==D(use['cap']) and use['symbol']==symbol and use['used']==review['used']
            assert status==('bought' if use['status']=='ok' else use['status'])
            source=prices.get((feed,micro,tag,symbol,cap))
            assert source and source['status']==use['status']
            screen=expected_order(rules,symbol,cap,fee,tape[feed,symbol,iso(clock-HOUR)][2])
            if screen is None:
                assert status=='close'
            else:
                filled=expected_order(rules,symbol,cap,fee,tape[feed,symbol,iso(clock+HOUR)][0])
                assert status==('bought' if filled else 'open')
            if status!='bought':
                assert not source or all(not source[col] for col in ('debit','net','gross','units'))
            reused[review['used']]+=1
        numbers[status]+=1
        assert (status=='bought')==(tag in sales)
        if tag not in sales:
            continue
        lot = sales[tag]
        assert lot['symbol']==symbol
        for field in FIELDS['Sales'].split():
            if source is None or field in ('settled','cap'):
                continue
            assert (lot[field]==source[field] if field in TEXT else D(lot[field])==D(source[field])),(k,tag,field)
        start, end = stamp(lot['entry']),stamp(lot['exit'])
        assert start==clock+HOUR and start<=end<=start+hold*HOUR<END
        assert lot['reason']==('time' if end==start+hold*HOUR else 'stop')
        qty,buy,sell,debit,credit,net = [D(lot[n]) for n in ('units','buy','sell','debit','credit','net')]
        assert min(qty,buy,sell,credit)>0 and D('.42')<=qty*buy<debit
        assert qty*buy*D('1.001')+fee==debit<=D(lot['cap'])==min(liquid/10,D('.62'))
        assert qty*sell*D('.999')-fee==credit and credit-debit==net<=D(lot['gross'])
        assert filled==(qty,buy,debit) and validate(rules,symbol,qty,sell)
        liquid-=debit
        assert liquid>=0
        pending = lot
        coin[symbol]+=net
        gross+=D(lot['gross'])
        best=max(best,net)
        rule=rules[symbol]
        tick,step=D(rule['tick']),D(rule['step'])
        opening=tape[feed,symbol,iso(start)][0]
        assert buy-tick<opening*D('1.001')<=buy
        assert qty%step==0 and debit+step*buy*D('1.001')>D(lot['cap'])
        assert buy%tick==sell%tick==0
        stop=buy*D('.85')
        for i in range(hold+1):
            t=start+i*HOUR
            op,low,cl=tape[feed,symbol,iso(t)]
            if i==hold or low<=stop:
                assert end==t
                ref=op if i==hold else min(op,stop)
                assert D(lot['gross'])==qty*(ref-opening)
                assert sell<=ref*D('.999')<sell+tick
                break
            assert validate(rules,symbol,qty,(cl*D('.999')//tick)*tick)
        if tag in prior:
            assert prior[tag]['symbol']==symbol
            assert start==stamp(prior[tag]['entry'])
            if D(prior[tag]['cap'])==D(lot['cap']):
                assert all(D(prior[tag][field])==D(lot[field]) for field in ('buy','units','debit'))
                if prior[tag]['reason']=='stop' or hold==24:
                    assert prior[tag]['exit']==lot['exit'] and lot['reason']==prior[tag]['reason']
                    assert D(prior[tag]['net'])==net
            common+=1
    assert len(usages[k])==sum(reused.values())
    assert numbers['bought']==len(sales)==int(new['sales'])
    assert sum(numbers.values())==len(sequence)
    assert int(new['refused_close'])==numbers['close']
    assert int(new['refused_open'])==numbers['open']
    counts=load(HERE/'Freeze.json')['windows'][feed+'|'+window]
    assert len(sequence)-numbers['blank']==counts['nonblank']
    assert sum(bool(x['symbol']) for x in prior_status.values())==counts['nonblank']
    assert D(new['cash'])==liquid==8+sum(coin.values())
    assert D(new['gross'])==gross and D(new['cost'])==gross+8-liquid
    assert D(new['no_best'])==liquid-best and D(new['drawdown'])==draw
    assert int(new['positive'])==sum(D(x['net'])>0 for x in sales.values())
    assert int(new['stops'])==sum(x['reason']=='stop' for x in sales.values())
    top=max([D(0),*coin.values()])
    assert D(new['no_asset'])==liquid-top
    assert new['top']==min((s for s,x in coin.items() if x==top and x>0),default='')
    assert D(new['no_zec'])==liquid-coin['ZEC']
    assert not D(new['outstanding_debit']) and D(new['remaining_cash'])==liquid
    assert not new['problem']
    omitted = set(prior)-set(sales)
    before, after=maxima(prior),maxima(sales)
    by_count=after['max_count']*before['count'] < before['max_count']*after['count']
    by_debit=D(after['max_debit'])*D(before['debit']) < D(before['max_debit'])*D(after['debit'])
    tests = dict(above_cash=liquid>8, above_daily=liquid>D(new['control']),above_passive=liquid>D(new['passive']))
    if window=='full':
        tests.update(sales=len(sales)>=100,no_best=liquid-best>8,no_asset=liquid-top>8)
    return dict(counts=dict(numbers), price_sources=dict(reused), shared=common,
                prior=old_account['cash'],selected=counts['nonblank'],transitions=dict(transitions),
                deployment=dict(before=before,after=after,lower_count=by_count,lower_debit=by_debit),
                days=len(sequence)//4, hours=len(sequence)*6,
                net_by_symbol={s:format(coin[s],'f') for s in ('BNB','BTC','ETH','SOL','TAO','XRP','ZEC')},
                removed=len(omitted), added=len(set(sales)-set(prior)),
                delta=format(liquid-D(old_account['cash']),'f'), daily_delta=format(liquid-D(new['control']),'f'), tests=tests)


def month_check(case, sales, cash, month_rows, best_rows):
    months={s['month']:s for s in month_rows if key(s)==case}
    start=datetime(2025 if case[0]=='full' else 2026,8,1)
    all_dates={(start+i*24*HOUR).strftime('%Y-%m') for i in range((END-start).days)}
    assert set(months)==all_dates
    net=Counter({m:D(0) for m in months})
    n=Counter()
    for sale in sales.values():
        m=sale['exit'][:7]
        n[m]+=1
        net[m]+=D(sale['credit'])-D(sale['debit'])
    for m,r in months.items():
        assert net[m]==D(r['net']) and n[m]==int(r['sales'])
    assert D(cash)==8+net.total()
    best=max([D(0),*net.values()])
    label=min((m for m,v in net.items() if v==best and v>0),default='')
    row,=[r for r in best_rows if key(r)==case]
    assert row['month']==label and D(row['removed'])==best and D(row['no_month'])==D(cash)-best
    return dict(best_month=label,removed_month_net=str(best),no_month=str(D(cash)-best),
                empty_months=sum(n[m]==0 for m in months))


def identity(r):
    return r['feed'],r['micro'],r['decision'],r['symbol'],D(r['cap'])


def reconcile(create=False):
    assert freeze()==SEAL
    plan,_=shared['schedules']()
    main,other=HERE/'retest',HERE/'critic'
    assert sha(main/'Receipt.json')==MAIN and sha(other/'Receipt.json')==OTHER
    a,b=load(main/'Receipt.json'),load(other/'Receipt.json')
    assert a['parent']==SEAL and a['freeze']==sha(main/'Freeze.json')
    assert a['plan']==shared['PLAN'] and a['prior_release']==shared['BEFORE']
    assert not a['problems'] and a['controls']==8 and a['reused_controls']
    assert a['schedule']==sha(HERE/'breadth/Schedule.csv') and a['rules']==sha(shared['RULES'])
    assert a['choices']==sha(OLD/'breadth/Choices.csv') and a['schedule_receipt']==sha(HERE/'breadth/Receipt.json')
    assert a['hours']==sha(HERE/'recovery/Hours.csv') and a['coverage_receipt']==sha(HERE/'recovery/Receipt.json')
    assert a['control_source']==sha(SOURCE/'Accounts.csv')
    assert b['inputs']==dict(frozen=sha(other/'Frozen.json'),coverage=sha(other/'Coverage.json'),lead=SEAL)
    assert set(a['files'])=={n+'.csv' for n in FIELDS} and set(b['files'])==set(a['files'])|{'Months.csv','BestMonth.csv'}
    for folder,cert in ((main,a),(other,b)):
        for name,h in cert['files'].items():
            assert sha(folder/name)==h
    assert sha(main/'Usage.csv')==a['usage_hash'] and sha(main/'New.csv')==a['new_hash']
    new=read(main/'New.csv')
    prices={identity(r):r for r in new}
    assert len(prices)==len(new)==a['new_keys']
    tape=shared['tape'](HERE/'recovery/Hours.csv')
    assert len(tape)==a['verified_hours']
    rules=load(shared['RULES'])
    seen=set()
    counts,origins=Counter(),Counter()
    uses=grouped(main,'Usage')
    for k in CASES:
        for r in uses[k].values():
            item=identity(r)
            duplicate=item in seen
            assert r['used']==('shared_day' if duplicate else 'computed')
            assert int(r['repeated'])==duplicate and int(r['calculated'])==(not duplicate)
            assert int(r['stock_prior'])==int(r['shared_prior'])==0
            assert r['status']==prices[item]['status']
            assert k[0]=='restart' if duplicate else k==key(prices[item])
            counts[('repeated_' if duplicate else 'first_')+('bought' if r['status']=='ok' else r['status'])]+=1
            origins[r['used']]+=1
            seen.add(item)
    assert seen==prices.keys() and origins==a['pricing'] and counts==b['reuse']
    assert origins.total()==counts.total()==a['usage_rows']
    tables={n:checked(n) for n in FIELDS}
    old={n:grouped(OLD,n) for n in FIELDS}
    sizes={n:sum(map(len,tables[n].values())) for n in FIELDS}
    assert sizes==a['sizes'] and sizes['Reviews']==9744 and sizes['Accounts']==8
    assert {n+'.csv':v for n,v in sizes.items()}|{'Months.csv':80,'BestMonth.csv':8}==b['sizes']
    months=read(other/'Months.csv')
    best=read(other/'BestMonth.csv')
    assert len(months)==80 and len(best)==8
    summary={}
    passed=set()
    for k in CASES:
        ident='|'.join(k)
        detail=account(k,plan,tables,old,prices,uses,tape,rules)
        detail.update(month_check(k,tables['Sales'][k],tables['Accounts'][k]['']['cash'],months,best))
        assert D(detail['prior'])==D(a['prior_comparison'][ident]['original'])
        assert D(detail['delta'])==D(a['prior_comparison'][ident]['difference'])
        assert a['gates'][ident]['complete']
        for field,ok in detail['tests'].items():
            alias={'above_daily':'control','above_cash':'cash','above_passive':'passive'}.get(field,field)
            assert a['gates'][ident][alias]==ok
        if all(detail['tests'].values()):
            passed.add(ident)
        assert detail['shared']+detail['removed']==len(old['Sales'][k])
        assert detail['shared']+detail['added']==len(tables['Sales'][k])
        summary[ident]=detail
    assert passed=={'|'.join(map(str,k)) for k in b['passed']} and a['numerical_pass']==(len(passed)==8)
    doc=dict(study='PIP-440',passed=a['numerical_pass'],cases_passed=sorted(passed),
             verified=sizes,freeze=SEAL,program=sha(HERE/'reconcile.py'),prior=shared['BEFORE'],
             primary=MAIN,independent=OTHER,files=a['files'],critic=b['files'],comparisons=summary,
             hold_hours=[24,72],entry_delay_hours=1,original_choices=True,choices=a['choices'],schedule=a['schedule'],rules=a['rules'],hours=a['hours'],new_quote_pairs=0,
             new_market_evidence=0,accepted_for_live_use=False,prices=len(prices),usage=dict(counts),
             missing=0,unresolved=0,control=a['control_source'])
    for name,pin in a['files'].items():
        assert save(name,(main/name).read_bytes(),create)==pin
    print('Agreement.json',save('Agreement.json',pack(doc),create),sizes)
    return doc


if __name__=='__main__':
    assert sys.argv[1:] in ([],['create'])
    reconcile(bool(sys.argv[1:]))
