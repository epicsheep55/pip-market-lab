"""Publish only independently verified six-hour assessments and completed sales."""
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
SEAL = 'a668167542e56d62bebdfdd6d433f906c1bbbe6b22979c8c2e21f64ed83cf310'
CASES = list(product(('full','restart'),('kucoin','binance'),('0','200')))
HOUR = timedelta(hours=1)
END = datetime(2026,12,1)
FIELDS = {
    'Accounts': 'sales cash passive no_best no_asset top missing unresolved control positive stops gross cost drawdown',
    'Reviews': 'decision symbol status',
    'Assessments': 'decision symbol status close estimate',
    'Sales': 'decision symbol entry exit reason units buy sell debit credit net gross settled cap',
}
TEXT = {'top','symbol','status','decision','entry','exit','reason'}


def load(path):
    return json.loads(path.read_bytes())


def key(r):
    return (r['window'], r.get('feed',r.get('execution')), r['micro'])


def grouped(folder, table):
    groups = defaultdict(dict)
    for row in read(folder/(table+'.csv')):
        if folder == SOURCE and (row['mode']!='daily' or row['execution']!=row['signal']):
            continue
        k = key(row)
        t = row.get('decision','')
        assert k in CASES and t not in groups[k],(folder,table,k,t)
        groups[k][t] = row
    assert set(groups)==set(CASES)
    return groups


def checked(table):
    primary = grouped(HERE/'retest',table)
    other = grouped(HERE/'critic',table)
    for k in CASES:
        assert primary[k].keys()==other[k].keys(),(k,table,sorted(primary[k].keys()^other[k].keys())[:3])
        for t, row in primary[k].items():
            for field in FIELDS[table].split():
                left,right = row[field],other[k][t][field]
                assert (left==right if field in TEXT or not left or not right else D(left)==D(right)),(k,t,table,field,left,right)
    return primary


def stamp(s):
    return datetime.strptime(s,'%Y-%m-%dT%H:00Z')


def validate_exit(k,lot,assessment,source,marks,rules):
    window,feed,micro=k
    d=stamp(lot['decision'])
    s=lot['symbol']
    assert s==assessment['symbol']==source['symbol']
    assert lot['entry']==source['entry'] and stamp(lot['entry'])==d+HOUR
    q,buy,debit=(D(lot[f]) for f in ('units','buy','debit'))
    assert all(D(lot[f])==D(source[f]) for f in ('units','buy','debit'))
    r=rules[s]
    tick=D(r['tick'])
    fee=D(micro)/1000000
    def term(i):
        return marks[feed,s,d+i*HOUR]
    def resale(raw):
        px=(raw*D('.999')//tick)*tick
        assert max(D(r['quote_min']),D(r['min_funds']))<=px*q<=D(r['quote_max'])
        return px,px*q*D('.999')-fee
    threshold=buy*D('.85')
    first_stop=next((i for i in range(1,7) if term(i)[1]<=threshold),None)
    if first_stop:
        assert assessment['status']=='stopped' and not assessment['close'] and not assessment['estimate']
    else:
        close=term(6)[2]
        assessment_value=resale(close)[1]
        assert D(assessment['close'])==close and D(assessment['estimate'])==assessment_value
        assert assessment['status']==('request' if assessment_value<debit else 'keep')
    scheduled=8 if assessment['status']=='request' else 25
    settled=stamp(lot['exit'])
    assert d+HOUR<=settled<=d+scheduled*HOUR
    i=(settled-d)//HOUR
    for earlier in range(1,i):
        assert term(earlier)[1]>threshold
        resale(term(earlier)[2])
    raw=term(i)[0]
    if i==scheduled:
        assert lot['reason']==('early' if scheduled==8 else 'time')
    else:
        assert lot['reason']=='stop' and term(i)[1]<=threshold
        raw=min(threshold,raw)
    assert (D(lot['sell']),D(lot['credit']))==resale(raw)
    assert D(lot['gross'])==q*(raw-term(1)[0])
    if lot['reason']!='early':
        for field in FIELDS['Sales'].split():
            if field in ('settled','cap'):
                continue
            assert (lot[field]==source[field] if field in TEXT else D(lot[field])==D(source[field])),(k,d,field)


def account(k, plan, tables, old, prices,marks,rules):
    window, feed, micro = k
    fee = D(micro) / 1000000
    new = tables['Accounts'][k]['']
    old_account = old['Accounts'][k]['']
    prior, sales = old['Sales'][k],tables['Sales'][k]
    reviews = tables['Reviews'][k]
    prior_status = old['Reviews'][k]
    assert int(new['missing'])==int(new['unresolved'])==int(old_account['missing'])==int(old_account['unresolved'])==0
    assert D(new['control'])==D(old_account['cash']) and D(new['passive'])==D(old_account['passive'])
    sequence = plan[window]
    assert len(sequence)==len(reviews)==len(prior_status)
    assessments=tables['Assessments'][k]
    assert assessments.keys()==sales.keys()
    numbers = Counter()
    common = 0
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
        assert review['symbol']==symbol
        assert prior_status[tag]['symbol']==symbol
        forced = ('blank' if not symbol else 'busy' if pending else
                  'late' if clock+25*HOUR>=END else None)
        if forced:
            assert status==forced and not review['used']
        else:
            assert status in ('close','open','bought') and review['used']
            assert min(liquid/10,D('.62'))==D('.62')
            source=prices[feed,micro,tag,symbol]
            assert status==('bought' if source['status']=='ok' else source['status'])
            assert review['used']==source['origin']
            reused[review['used']]+=1
        numbers[status]+=1
        assert (status=='bought')==(tag in sales)
        if tag not in sales:
            continue
        lot = sales[tag]
        assert lot['symbol']==symbol
        validate_exit(k,lot,assessments[tag],source,marks,rules)
        qty,buy,sell,debit,credit,net = [D(lot[n]) for n in ('units','buy','sell','debit','credit','net')]
        assert min(qty,buy,sell,credit)>0 and D('.42')<=qty*buy<debit
        assert qty*buy*D('1.001')+fee==debit<=D(lot['cap'])==min(liquid/10,D('.62'))
        assert qty*sell*D('.999')-fee==credit and credit-debit==net<=D(lot['gross'])
        liquid-=debit
        assert liquid>=0
        pending = lot
        coin[symbol]+=net
        gross+=D(lot['gross'])
        best=max(best,net)
        if tag in prior:
            previous = prior[tag]
            assert previous['symbol']==symbol
            assert D(previous['cap'])==D(lot['cap']) and previous['entry']==lot['entry']
            assert all(D(previous[f])==D(lot[f]) for f in ('units','buy','debit'))
            common+=1
    assert numbers['bought']==len(sales)==int(new['sales'])
    assert sum(numbers.values())==len(sequence)
    assert int(new['refused_close'])==numbers['close']
    assert int(new['refused_open'])==numbers['open']
    counts=load(HERE/'Freeze.json')['counts'][feed+'|'+window]
    assert len(sequence)-numbers['blank']==counts['tested']
    assert sum(bool(x['symbol']) for x in prior_status.values())==counts['tested']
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
    direct = sum(not reviews[t]['symbol'] for t in omitted)
    tests = dict(above_cash=liquid>8, above_daily=liquid>D(new['control']),above_passive=liquid>D(new['passive']))
    if window=='full':
        tests.update(sales=len(sales)>=100,no_best=liquid-best>8,no_asset=liquid-top>8)
    return dict(counts=dict(numbers), price_sources=dict(reused), common_daily_lots=common,
                original=counts['tested'], assessments=dict(Counter(r['status'] for r in assessments.values())),
                exits=dict(Counter(r['reason'] for r in sales.values())),
                days=len(sequence)//4, hours=len(sequence)*6,
                net_by_symbol={s:format(coin[s],'f') for s in ('BNB','BTC','ETH','SOL','TAO','XRP','ZEC')},
                outside_signal=direct, removed=len(omitted), added=len(set(sales)-set(prior)),
                delta=format(liquid-D(new['control']),'f'), tests=tests)


def selections():
    source=read(SOURCE/'Picks.csv')
    return {window:source[-n:] for window,n in shared['WINDOWS'].items()}


def reconcile(create):
    assert freeze()==SEAL
    plan=selections()
    receipt=HERE/'retest/Receipt.json'
    assert sha(receipt)=='06884548ee2d84602661c015add5029a951ad375db3d0cd8bbc6f814d1c8be23'
    a=load(receipt)
    assert a['parent']==SEAL and not a['problems'] and a['reused_controls']
    assert a['freeze']==sha(HERE/'retest/Freeze.json')=='5a5296a5da96242b81b8071384311823154a3812eb4620ed1ab522812604433f'
    for name,pin in load(HERE/'retest/Freeze.json').items():
        assert sha(shared['LAB']/name)==pin
    independent=HERE/'critic/Frozen.json'
    report=HERE/'critic/Receipt.json'
    proof=load(report)
    assert sha(report)=='5b8b910d97340b8e2f759c1778eb9993e87e75814d134c96f1351b7c563a5749'
    audited=HERE/'critic/Coverage.json'
    assert sha(audited)=='8f12b87df32ce462ed940ade56c5c75a3dab2288fce4aa87c9585074d28927f4'
    assert sha(independent)==load(audited)['seal']
    pp=shared['PRICES']/'Opportunities.csv'
    assert a['opportunities']==sha(pp)
    assert a['checked']==3560 and a['controls']==8
    assert a['hours']==sha(HERE/'breadth/Hours.csv') and a['rules']==sha(shared['RULES'])
    rules=load(shared['RULES'])
    marks={(r['feed'],r['symbol'],stamp(r['hour'])):tuple(D(r[f]) for f in ('open','low','close'))
           for r in read(HERE/'breadth/Hours.csv')}
    assert proof['files'].keys()==a['files'].keys()
    for name,pin in proof['files'].items():
        assert sha(HERE/'critic'/name)==pin
    assert a['schedule']==sha(SOURCE/'Picks.csv') and a['plan']==sha(HERE/'Plan.md')
    prices={(s['feed'],s['micro'],s['decision'],s['symbol']):s for s in read(pp)}
    assert len(prices)==3560
    assert set(a['files'])=={f+'.csv' for f in FIELDS}
    for name,pin in a['files'].items():
        assert sha(HERE/'retest'/name)==pin
    assert sha(HERE/'retest/New.csv')==a['new_hash']
    new_keys=read(HERE/'retest/New.csv')
    assert len(new_keys)==len({(r['feed'],r['micro'],r['decision'],r['symbol'],D(r['cap'])) for r in new_keys})==a['new_keys']
    tables={n:checked(n) for n in FIELDS}
    old={n:grouped(SOURCE,n) for n in FIELDS if n!='Assessments'}
    sizes={n:sum(map(len,tables[n].values())) for n in FIELDS}
    assert sizes==a['sizes']
    assert {n+'.csv':size for n,size in sizes.items()}==proof['sizes']
    summary={}
    usage=Counter()
    for case in CASES:
        tag='|'.join(case)
        detail=account(case,plan,tables,old,prices,marks,rules)
        usage.update(detail['price_sources'])
        summary[tag]=detail
        assert a['gates'][tag]['complete']
        for name,passed in detail['tests'].items():
            prior={'above_cash':'cash','above_daily':'control','above_passive':'passive'}.get(name,name)
            assert a['gates'][tag][prior]==passed
        assert detail['outside_signal']==0
    checks=Counter(r['status'] for g in tables['Assessments'].values() for r in g.values())
    exits=Counter(r['reason'] for g in tables['Sales'].values() for r in g.values())
    assert checks==a['assessments'] and exits==a['reasons']
    assert exits['time']+exits['stop']==proof['unchanged']
    unique={(k[1],k[2],t,r['symbol']) for k,g in tables['Sales'].items() for t,r in g.items()}
    early={(k[1],k[2],t,r['symbol']) for k,g in tables['Sales'].items() for t,r in g.items() if r['reason']=='early'}
    assert len(unique)==a['unique_assessed'] and len(early)==a['unique_early']
    assert usage==Counter(a['pricing'])
    assert len(new_keys)==a['new_keys']==0 and usage['computed']==0
    passed=all(all(x['tests'].values()) for x in summary.values())
    assert passed==a['numerical_pass']
    assert proof['inputs']=={'seal':sha(independent),'coverage':sha(audited),'lead':SEAL}
    eligible={tag for tag,results in summary.items() if all(results['tests'].values())}
    assert eligible=={'|'.join(map(str,k)) for k in proof['passed']}
    info=dict(passed=passed, verified=sizes, freeze=SEAL, program=sha(HERE/'reconcile.py'),
              primary=sha(receipt), critic_freeze=sha(independent), critic_receipt=sha(report),
              critic={name:sha(HERE/'critic'/name) for name in a['files']},
              comparisons=summary, pricing=dict(usage), newly_priced=len(new_keys),
              opportunities=sha(pp), new_quote_pairs=0, proven_timely_receipts=0, accepted_for_live_use=False,
              schedule=sha(SOURCE/'Picks.csv'), hours=sha(HERE/'breadth/Hours.csv'),
              assessments=dict(checks),exits=dict(exits),unique_funded=len(unique),
              unique_early_sales=len(early),files=a['files'])
    for name,pin in a['files'].items():
        assert save(name,(HERE/'retest'/name).read_bytes(),create)==pin
    print('Agreement.json',save('Agreement.json',pack(info),create))
    print(sizes,usage,'passed',passed)
    return info


if __name__=='__main__':
    assert sys.argv[1:] in ([],['create'])
    reconcile(bool(sys.argv[1:]))
