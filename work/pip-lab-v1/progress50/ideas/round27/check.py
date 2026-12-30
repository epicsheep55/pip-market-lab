"""Publish only independently verified matched-feed daily accounts."""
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
SEAL = '9e7fd32f8b772e9d19e4a871a638d8dd0bbb7fc7991aca696f36a0b56c44af38'
CASES = list(product(('full','restart'),('kucoin','binance'),('0','200')))
HOUR = timedelta(hours=1)
END = datetime(2026,12,1)
FIELDS = {
    'Accounts': 'sales cash passive no_best no_asset top missing unresolved control positive stops gross cost drawdown',
    'Reviews': 'decision symbol status',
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
                assert (left==right if field in TEXT else D(left)==D(right)),(k,t,table,field,left,right)
    return primary


def stamp(s):
    return datetime.strptime(s,'%Y-%m-%dT%H:00Z')


def account(k, plan, tables, old):
    window, feed, micro = k
    fee = D(micro) / 1000000
    new = tables['Accounts'][k]['']
    old_account = old['Accounts'][k]['']
    prior, sales = old['Sales'][k],tables['Sales'][k]
    reviews = tables['Reviews'][k]
    prior_status = old['Reviews'][k]
    assert int(new['missing'])==int(new['unresolved'])==int(old_account['missing'])==int(old_account['unresolved'])==0
    assert D(new['control'])==D(old_account['cash']) and D(new['passive'])==D(old_account['passive'])
    sequence = plan if window=='full' else plan[-488:]
    assert len(sequence)==len(reviews)==len(prior_status)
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
        symbol = item['consensus']
        assert review['symbol'] == symbol and prior_status[tag]['symbol']==item[feed]
        if symbol:
            assert item['kucoin']==item['binance']==symbol
        forced = ('blank' if not symbol else 'busy' if pending else
                  'late' if clock+25*HOUR>=END else None)
        if forced:
            assert status==forced and not review['used']
        else:
            assert status in ('close','open','bought') and review['used']
            reused[review['used']]+=1
        numbers[status]+=1
        assert (status=='bought')==(tag in sales)
        if tag not in sales:
            continue
        lot = sales[tag]
        assert lot['symbol']==symbol
        start, end = stamp(lot['entry']),stamp(lot['exit'])
        assert start==clock+HOUR and start<=end<=start+24*HOUR<END
        assert lot['reason']==('time' if end==start+24*HOUR else 'stop')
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
            if D(previous['cap'])==D(lot['cap']):
                for field in FIELDS['Sales'].split():
                    if field=='settled':
                        continue
                    assert (previous[field]==lot[field] if field in TEXT else D(previous[field])==D(lot[field]))
                common+=1
    assert numbers['bought']==len(sales)==int(new['sales'])
    assert sum(numbers.values())==len(sequence)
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
                outside_signal=direct, removed=len(omitted), added=len(set(sales)-set(prior)),
                delta=format(liquid-D(new['control']),'f'), tests=tests)


def selections():
    plan = read(HERE/'breadth/Choices.csv')
    other = read(HERE/'critic/Schedule.csv')
    assert sha(HERE/'critic/Schedule.csv')=='a40672ca212cc57d334bfcdb5b092f13382409c67989c20782cc60515bd4d9d8'
    for a,b in zip(plan,other,strict=True):
        if b['reason']=='same':
            b['reason']='agree'
        assert a==b
    audit=load(HERE/'dip/Timing.json')
    rows=read(HERE/'dip/SignalHours.csv')
    assert sum(x['restart']=='True' for x in rows)==195 and len(rows)==851
    assert audit['counts']['full']['same_nonblank_with_joint_receipt']==0
    assert audit['counts']['restart']['same_nonblank_with_joint_receipt']==0
    for x,y in zip([q for q in plan if q['consensus']],rows,strict=True):
        assert x['decision']==y['decision_utc'] and x['consensus']==y['ticker']
        t=stamp(x['decision'])
        assert stamp(y['first_open_utc'])==t-168*HOUR and stamp(y['last_open_utc'])==t-HOUR
        assert stamp(y['planned_entry_utc'])==t+HOUR and t+25*HOUR<END
    return plan


def reconcile(create):
    assert freeze()==SEAL
    plan=selections()
    receipt=HERE/'retest/Receipt.json'
    assert sha(receipt)=='08b529779a71bcbb505f4a45e3bc4e58c47421992354b7ba15ee2b497075e797'
    a=load(receipt)
    assert a['parent']==SEAL and not a['problems'] and a['reused_controls']
    assert a['freeze']==sha(HERE/'retest/Freeze.json')=='5de828eb8a27f5ac588d2e76712d6f474b4dba91d54895520808c019c8ae2e5c'
    for name,pin in load(HERE/'retest/Freeze.json').items():
        assert sha(shared['LAB']/name)==pin
    assert sha(HERE/'critic/Frozen-v2.json')=='91c8131c9376677ae64c1ea906ddd0fd917d792d6db593b851a7099274c0d253'
    assert sha(HERE/'critic/check_v2.py')=='1060c08f14494ca7ecffff388eba975942f9a62e32dbee8f3eb86b15e9359bf2'
    assert set(a['files'])=={f+'.csv' for f in FIELDS}
    for name,pin in a['files'].items():
        assert sha(HERE/'retest'/name)==pin
    assert sha(HERE/'retest/New.csv')==a['new_hash']
    new_keys=read(HERE/'retest/New.csv')
    assert len(new_keys)==len({(r['feed'],r['micro'],r['decision'],r['symbol'],D(r['cap'])) for r in new_keys})==a['new_keys']
    tables={n:checked(n) for n in FIELDS}
    old={n:grouped(SOURCE,n) for n in FIELDS}
    sizes={n:sum(map(len,tables[n].values())) for n in FIELDS}
    assert sizes==a['sizes']
    summary={}
    usage=Counter()
    for case in CASES:
        tag='|'.join(case)
        detail=account(case,plan,tables,old)
        usage.update(detail['price_sources'])
        summary[tag]=detail
        assert a['gates'][tag]['complete']
        for name,passed in detail['tests'].items():
            prior={'above_cash':'cash','above_daily':'control','above_passive':'passive'}.get(name,name)
            assert a['gates'][tag][prior]==passed
        assert detail['outside_signal']==dict(full=dict(kucoin=12,binance=14),restart=dict(kucoin=4,binance=5))[case[0]][case[1]]
    assert usage==Counter(a['pricing']) and usage['computed']==len(new_keys)
    for r in new_keys:
        rv=tables['Reviews'][key(r)][r['decision']]
        assert rv['symbol']==r['symbol'] and rv['used']=='computed'
        assert rv['status']==('bought' if r['status']=='ok' else r['status'])
    passed=all(all(x['tests'].values()) for x in summary.values())
    assert passed==a['numerical_pass']
    info=dict(passed=passed, verified=sizes, freeze=SEAL, program=sha(HERE/'check.py'),
              primary=sha(receipt), critic_freeze=sha(HERE/'critic/Frozen-v2.json'),
              critic={name:sha(HERE/'critic'/name) for name in a['files']},
              comparisons=summary, pricing=dict(usage), newly_priced=len(new_keys),
              new_quote_pairs=0, proven_joint_receipts=0, accepted_for_live_use=False,
              schedule=sha(HERE/'breadth/Choices.csv'), files=a['files'])
    for name,pin in a['files'].items():
        assert save(name,(HERE/'retest'/name).read_bytes(),create)==pin
    print('Agreement.json',save('Agreement.json',pack(info),create))
    print(sizes,usage,'passed',passed)
    return info


if __name__=='__main__':
    assert sys.argv[1:] in ([],['create'])
    reconcile(bool(sys.argv[1:]))
