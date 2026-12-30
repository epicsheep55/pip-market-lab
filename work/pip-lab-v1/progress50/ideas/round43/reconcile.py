"""Publish only independently verified repeat checks and completed sales."""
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
SEAL = '7746f216e8dcba666661593114def52f9e8fd570025600654f208b963a614469'
CASES = list(product(('full','restart'),('kucoin','binance'),('0','200')))
HOUR = timedelta(hours=1)
END = datetime(2026,12,1)
FIELDS = {
    'Accounts': 'sales cash passive no_best no_asset top missing unresolved control positive stops gross cost drawdown',
    'Reviews': 'decision symbol status',
    'Renewals': 'decision symbol status review fresh cap',
    'Sales': 'decision symbol entry exit reason units buy sell debit credit net gross settled cap',
}
TEXT = {'top','review','fresh','symbol','status','decision','entry','exit','reason'}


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


def validate_exit(k,lot,renewal,expected,marks,rules,fresh,after):
    window,feed,micro=k
    d=stamp(lot['decision'])
    s=lot['symbol']
    assert s==renewal['symbol']==expected['symbol']
    assert stamp(lot['entry'])==d+HOUR
    q,buy,debit=(D(lot[f]) for f in ('units','buy','debit'))
    assert all(D(lot[f])==D(expected[f]) for f in ('units','buy','debit'))
    r={f:D(value) for f,value in rules[s].items()}
    tick=r['tick']
    fee=D(micro)/1000000
    def term(i):
        return marks[feed,s,d+i*HOUR]
    def resale(raw):
        px=(raw*D('.999')//tick)*tick
        assert max(r['quote_min'],r['min_funds'])<=px*q<=r['quote_max']
        return px,px*q*D('.999')-fee
    assert r['minimum']<=q<=r['maximum'] and not q%r['step']
    assert buy-tick<term(1)[0]*D('1.001')<=buy
    assert debit<=D(lot['cap'])<debit+r['step']*buy*D('1.001')
    threshold=buy*D('.85')
    resale(threshold)
    assert stamp(renewal['review'])==d+24*HOUR
    assert renewal['fresh']==fresh
    cap=min(D('.62'),after/10)
    assert D(renewal['cap'])==cap and after>=0
    def fits(raw):
        rate=(raw*D('1.001')/tick).to_integral_value(rounding='ROUND_CEILING')*tick
        units=(cap-fee)//(r['step']*rate*D('1.001'))*r['step']
        stress=(rate*D('.85')*D('.999')//tick)*tick
        lower=max(r['quote_min'],r['min_funds'])
        return (r['minimum']<=units<=r['maximum'] and units*rate>=D('.42') and
                lower<=stress*units<=rate*units<=r['quote_max'])
    status=('stopped' if any(term(i)[1]<=threshold for i in range(1,24)) else
            'late' if d+49*HOUR>=END else 'different' if fresh!=s else
            'close' if not fits(term(17)[2]) else 'open' if not fits(term(19)[0]) else 'extended')
    assert renewal['status']==status,(k,d,renewal,status)
    scheduled=49 if status=='extended' else 25
    settled=stamp(lot['exit'])
    assert d+HOUR<=settled<=d+scheduled*HOUR<END
    i=(settled-d)//HOUR
    for earlier in range(1,i):
        assert term(earlier)[1]>threshold
        resale(term(earlier)[2])
    raw=term(i)[0]
    if i==scheduled:
        assert lot['reason']=='time'
    else:
        assert lot['reason']=='stop' and term(i)[1]<=threshold
        raw=min(threshold,raw)
    assert (D(lot['sell']),D(lot['credit']))==resale(raw)
    assert D(lot['gross'])==q*(raw-term(1)[0])
    if status!='extended' or i<25:
        for field in FIELDS['Sales'].split():
            if field in ('settled','cap'):
                continue
            assert (lot[field]==expected[field] if field in TEXT else D(lot[field])==D(expected[field])),(k,d,field)
    return (status=='extended' and i>=25)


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
    renewals=tables['Renewals'][k]
    assert renewals.keys()==sales.keys()
    numbers = Counter()
    common = delayed = 0
    calendar = {stamp(r['decision']): r[feed] for r in sequence}
    daily_debit=sum(D(r['debit']) for r in prior.values())
    daily_cost=sum(D(r['gross'])-D(r['net']) for r in prior.values())
    assert daily_cost==D(old_account['cost']) and len(prior)==int(old_account['sales'])
    assert 8+sum(D(r['net']) for r in prior.values())==D(old_account['cash'])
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
            cap=min(liquid/10,D('.62'))
            source=prices[feed,micro,tag,symbol,cap]
            assert status==('bought' if source['status']=='ok' else source['status'])
            if cap==D('.62'):
                assert review['used']==source['origin']
            else:
                assert review['used'] in ('computed','shared_day')
            reused[review['used']]+=1
        numbers[status]+=1
        assert (status=='bought')==(tag in sales)
        if tag not in sales:
            continue
        lot = sales[tag]
        assert lot['symbol']==symbol
        delayed+=validate_exit(k,lot,renewals[tag],source,marks,rules,calendar[clock+18*HOUR],liquid-D(lot['debit']))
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
            assert previous['entry']==lot['entry']
            if D(previous['cap'])==D(lot['cap']):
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
    debit=sum(D(r['debit']) for r in sales.values())
    tests = dict(clear=True,cash_pass=liquid>8, daily_pass=liquid>D(new['control']),passive_pass=liquid>D(new['passive']))
    if window=='full':
        tests.update(volume_pass=len(sales)>=100,best_pass=liquid-best>8,asset_pass=liquid-top>8,
                     count_down=len(sales)<len(prior),debit_down=debit<daily_debit,cost_down=D(new['cost'])<daily_cost)
    return dict(counts=dict(numbers), price_sources=dict(reused), common_daily_lots=common,
                original=counts['tested'], renewals=dict(Counter(r['status'] for r in renewals.values())),
                exits=dict(Counter(r['reason'] for r in sales.values())),
                delayed=delayed, daily_sales=len(prior), debit=str(debit), daily_debit=str(daily_debit),
                daily_cost=str(daily_cost), saved=str(daily_cost-D(new['cost'])),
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
    assert sha(receipt)=='324d2c58a683cb3079ce96201ac0fe5dcf871799c5d2bd632e96f8ed6a39b5ff'
    a=load(receipt)
    assert a['parent']==SEAL and not a['problems'] and a['reused_controls']
    assert a['freeze']==sha(HERE/'retest/Freeze.json')
    independent=HERE/'critic/Frozen.json'
    report=HERE/'critic/Receipt.json'
    proof=load(report)
    assert sha(report)=='b2777af92fc1c45a6be2bbea894ed4277a9938c2713bdd5e8239d15ec0cf7c3a'
    audited=HERE/'critic/Coverage.json'
    assert sha(independent)==load(audited)['seal']
    pp=shared['PRICES']/'Opportunities.csv'
    assert a['opportunities']==sha(pp)
    assert a['checked']==3560 and a['controls']==8
    assert a['held']==sha(HERE/'recovery/Held.csv') and a['held_keys']==67
    assert a['hours']==sha(HERE/'breadth/Hours.csv') and a['rules']==sha(shared['RULES'])
    rules=load(shared['RULES'])
    marks={(r['feed'],r['symbol'],stamp(r['hour'])):tuple(D(r[f]) for f in ('open','low','close'))
           for r in read(HERE/'breadth/Hours.csv')}
    assert set(proof['files'])==set(a['files'])|{'Checks.csv'}
    for name,pin in proof['files'].items():
        assert sha(HERE/'critic'/name)==pin
    assert a['schedule']==sha(SOURCE/'Picks.csv') and a['plan']==sha(HERE/'Plan.md')
    prices={(s['feed'],s['micro'],s['decision'],s['symbol'],D('.62')):s for s in read(pp)}
    assert len(prices)==3560
    assert set(a['files'])=={f+'.csv' for f in FIELDS}
    for name,pin in a['files'].items():
        assert sha(HERE/'retest'/name)==pin
    assert sha(HERE/'retest/New.csv')==a['new_hash']
    new_keys=read(HERE/'retest/New.csv')
    assert len(new_keys)==a['new_keys']
    for row in new_keys:
        k=(row['feed'],row['micro'],row['decision'],row['symbol'],D(row['cap']))
        assert k not in prices and k[-1]<D('.62')
        prices[k]=row
    tables={n:checked(n) for n in FIELDS}
    old={n:grouped(SOURCE,n) for n in FIELDS if n!='Renewals'}
    sizes={n:sum(map(len,tables[n].values())) for n in FIELDS}
    assert sizes==a['sizes']
    assert {n+'.csv':size for n,size in sizes.items()}|{'Checks.csv':8}==proof['sizes']
    summary={}
    usage=Counter()
    judgments={key(r):r for r in read(HERE/'critic/Checks.csv')}
    assert len(judgments)==8
    names=dict(clear='complete',cash_pass='cash',daily_pass='control',passive_pass='passive',
               volume_pass='sales',count_down='fewer_sales',debit_down='lower_debits',cost_down='lower_cost',
               asset_pass='no_asset',best_pass='no_best')
    for case in CASES:
        tag='|'.join(case)
        detail=account(case,plan,tables,old,prices,marks,rules)
        usage.update(detail['price_sources'])
        summary[tag]=detail
        assert a['gates'][tag]=={names[n]:v for n,v in detail['tests'].items()}
        independent_result=judgments[case]
        for n in names:
            if n in detail['tests']:
                assert independent_result[n]==str(int(detail['tests'][n]))
            else:
                assert independent_result[n]==''
        for field in ('debit','daily_debit','daily_cost','daily_sales'):
            assert D(independent_result[field])==D(detail[field])
        assert detail['outside_signal']==0
    checks=Counter(r['status'] for g in tables['Renewals'].values() for r in g.values())
    exits=Counter(r['reason'] for g in tables['Sales'].values() for r in g.values())
    assert checks==a['renewals'] and exits==a['reasons']
    unique={(k[1],k[2],t,r['symbol'],D(r['cap']),D(tables['Renewals'][k][t]['cap']))
            for k,g in tables['Sales'].items() for t,r in g.items()}
    assert len(unique)==a['unique_assessed']
    assert usage==Counter(a['pricing'])
    assert len(new_keys)==usage['computed']
    passed=all(all(x['tests'].values()) for x in summary.values())
    assert passed==a['numerical_pass']
    assert proof['inputs']=={'seal':sha(independent),'coverage':sha(audited),'lead':SEAL}
    eligible={tag for tag,results in summary.items() if all(results['tests'].values())}
    assert eligible=={'|'.join(map(str,k)) for k in proof['passed']}
    info=dict(passed=passed, verified=sizes, freeze=SEAL, program=sha(HERE/'reconcile.py'),
              primary=sha(receipt), critic_freeze=sha(independent), critic_receipt=sha(report),
              critic=proof['files'], comparisons=summary, pricing=dict(usage), newly_sized=len(new_keys),
              opportunities=sha(pp), new_quote_pairs=0, proven_timely_receipts=0, accepted_for_live_use=False,
              schedule=sha(SOURCE/'Picks.csv'), hours=sha(HERE/'breadth/Hours.csv'),
              renewals=dict(checks),exits=dict(exits),unique_funded=len(unique),files=a['files'])
    for name,pin in a['files'].items():
        assert save(name,(HERE/'retest'/name).read_bytes(),create)==pin
    print('Agreement.json',save('Agreement.json',pack(info),create))
    print(sizes,usage,'passed',passed)
    return info


if __name__=='__main__':
    assert sys.argv[1:] in ([],['create'])
    reconcile(bool(sys.argv[1:]))
