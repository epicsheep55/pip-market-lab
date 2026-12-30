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
SEAL = 'd46c985ae18a00bcea9eb123743194fe03f1f20214eeccbb147ad959dbec5a11'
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
    if table in ('Sales','Usage'):
        for k in CASES:
            groups.setdefault(k,{})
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


def maxima(records):
    n = Counter()
    debits = Counter()
    for r in records.values():
        n[r['symbol']]+=1
        debits[r['symbol']]+=D(r['debit'])
    return dict(max_count=max(n.values(),default=0),count=n.total(),max_debit=format(max(debits.values(),default=D(0)),'f'),
                debit=format(debits.total(),'f'))


def account(k, plan, tables, old, prices, usages):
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
    numbers = Counter()
    common = substituted = 0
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
        assert prior_status[tag]['symbol']==item['original'][feed]
        forced = ('blank' if not symbol else 'busy' if pending else
                  'late' if clock+25*HOUR>=END else None)
        if forced:
            assert status==forced and not review['used'] and tag not in usages[k]
        else:
            assert status in ('close','open','bought') and review['used']
            cap=min(liquid/10,D('.62'))
            use=usages[k][tag]
            assert cap==D(use['cap']) and use['symbol']==symbol and use['used']==review['used']
            assert status==('bought' if use['status']=='ok' else use['status'])
            source=prices.get((feed,micro,tag,symbol,cap))
            if source:
                assert source['status']==use['status']
            else:
                assert use['stock_prior']=='1'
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
        if tag in prior and prior[tag]['symbol']!=symbol:
            substituted+=1
        elif tag in prior:
            previous = prior[tag]
            if D(previous['cap'])==D(lot['cap']):
                for field in FIELDS['Sales'].split():
                    if field=='settled':
                        continue
                    assert (previous[field]==lot[field] if field in TEXT else D(previous[field])==D(lot[field]))
                common+=1
    assert len(usages[k])==sum(reused.values())
    assert numbers['bought']==len(sales)==int(new['sales'])
    assert sum(numbers.values())==len(sequence)
    assert int(new['refused_close'])==numbers['close']
    assert int(new['refused_open'])==numbers['open']
    counts=load(HERE/'Freeze.json')['counts'][feed+'|'+window]
    assert len(sequence)-numbers['blank']==counts['selected']
    assert sum(bool(x['symbol']) for x in prior_status.values())==counts['prior']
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
    return dict(counts=dict(numbers), price_sources=dict(reused), common_daily_lots=common,
                original=counts['prior'], selected=counts['selected'], selection=counts['overlap'],
                deployment=dict(before=before,after=after,lower_count=by_count,lower_debit=by_debit),
                days=len(sequence)//4, hours=len(sequence)*6,
                net_by_symbol={s:format(coin[s],'f') for s in ('BNB','BTC','ETH','SOL','TAO','XRP','ZEC')},
                substituted=substituted, removed=len(omitted), added=len(set(sales)-set(prior)),
                delta=format(liquid-D(new['control']),'f'), tests=tests)


def selections():
    schedule=read(HERE/'breadth/Choices.csv')
    source=read(SOURCE/'Picks.csv')
    plan={}
    for window,n in shared['WINDOWS'].items():
        plan[window]=[dict(r) for r in schedule[-n:]]
        for item,original in zip(plan[window],source[-n:],strict=True):
            assert original['decision']==item['decision']
            item['original']=original
    return plan


def reconcile(create):
    assert freeze()==SEAL
    plan=selections()
    receipt=HERE/'retest/Receipt.json'
    assert sha(receipt)=='3ff5dd04354cb09c3f3c86965f63087cb380e65577e887e25a6f9f7817ca49dc'
    a=load(receipt)
    assert a['parent']==SEAL and not a['problems'] and a['reused_controls']
    assert a['freeze']==sha(HERE/'retest/Freeze.json')=='c7183fe3743ce6b9c355b5e4c9f7f95ac703e1e215b978b8213f4c2a16a9fc1f'
    for name,pin in load(HERE/'retest/Freeze.json').items():
        assert sha(shared['LAB'].parent/name)==pin
    independent=HERE/'critic/Frozen.json'
    report=HERE/'critic/Receipt.json'
    proof=load(report)
    assert sha(report)=='acf4c6cea0649671f826d832f0cd861bed31be90f4347fbdf4e08e3d38aeecdb'
    assert sha(independent)=='37ebad158c201748ae4d29502358080320af76279ad8d8e543d6a5a314c11e34'
    assert sha(HERE/'critic/check.py')=='318a6516e7afe8fe3c5e03edff3e22f0cc66fa5de91cff8f7d78798cf5f1ec65'
    pp=shared['PRICES']/'Opportunities.csv'
    assert a['opportunities']==sha(pp)
    assert a['checked']==a['prior_keys']==30102 and a['controls']==8
    assert a['terms']==sha(HERE.parent/'round39/Terms.csv')
    assert a['inventory']==sha(HERE/'recovery/Gaps.csv')
    assert a['supplement']==sha(HERE/'recovery/Supplement.csv')
    assert a['possible']==3758 and a['full_cap_gaps']==1096
    assert a['control_source']==sha(SOURCE/'Accounts.csv')
    assert proof['files'].keys()==a['files'].keys()
    for name,pin in proof['files'].items():
        assert sha(HERE/'critic'/name)==pin
    assert a['schedule']==sha(HERE/'breadth/Choices.csv') and a['plan']==sha(HERE/'Plan.md')
    def appointment(r):
        return r['feed'],r['micro'],r['decision'],r['symbol'],D(r.get('cap','0.62'))
    prices={appointment(s):s for s in read(pp)}
    assert len(prices)==3560
    all_terms=read(HERE.parent/'round39/Terms.csv')
    assert len(all_terms)==24920
    for r in all_terms:
        key=appointment(r)
        if key in prices:
            source=prices[key]
            assert source['status']==r['status']
            if r['status']=='ok':
                for field in FIELDS['Sales'].split():
                    if field not in ('settled','cap'):
                        assert (r[field]==source[field] if field in TEXT else D(r[field])==D(source[field]))
        prices[key]=r
    del all_terms
    for r in read(HERE.parent/'round37/retest/New.csv'):
        prices.setdefault(appointment(r),r)
    gaps={appointment(r) for r in read(HERE/'recovery/Gaps.csv')}
    assert not gaps&prices.keys()
    assert set(a['files'])=={f+'.csv' for f in FIELDS}
    for name,pin in a['files'].items():
        assert sha(HERE/'retest'/name)==pin
    assert sha(HERE/'retest/New.csv')==a['new_hash']
    new_keys=read(HERE/'retest/New.csv')
    assert len(new_keys)==len({(r['feed'],r['micro'],r['decision'],r['symbol'],D(r['cap'])) for r in new_keys})==a['new_keys']
    for r in new_keys:
        assert appointment(r) not in prices
        assert appointment(r) in gaps or D(r['cap'])<D('.62')
        prices[appointment(r)]=r
    assert sha(HERE/'retest/Usage.csv')==a['usage_hash']
    usages=grouped(HERE/'retest','Usage')
    known={}
    generated=set()
    counts=Counter()
    for k in CASES:
        for tag,r in usages[k].items():
            item=appointment(r)
            repeated=item in known
            assert repeated==bool(int(r['repeated']))
            if repeated:
                assert k[0]=='restart' and known[item]==r['status']
            known[item]=r['status']
            counts[('overlap_' if repeated else 'new_')+r['status']]+=1
            prior=r['stock_prior']=='1' or r['shared_prior']=='1'
            assert bool(int(r['calculated']))==(r['used']=='computed')==(not prior and not repeated)
            if r['used']=='computed':
                generated.add(item)
    assert generated=={appointment(r) for r in new_keys}
    assert generated&gaps==known.keys()&gaps
    assert len(generated&gaps)==a['gap_usage']['full_cap_priced']
    assert len(gaps-generated)==a['gap_usage']['full_cap_unused']
    assert len(generated-gaps)==a['gap_usage']['smaller_priced']
    assert counts==proof['reuse'] and sum(counts.values())==a['usage_rows']
    tables={n:checked(n) for n in FIELDS}
    old={n:grouped(SOURCE,n) for n in FIELDS}
    sizes={n:sum(map(len,tables[n].values())) for n in FIELDS}
    assert sizes==a['sizes']
    assert {n+'.csv':size for n,size in sizes.items()}==proof['sizes']
    summary={}
    usage=Counter()
    for case in CASES:
        tag='|'.join(case)
        detail=account(case,plan,tables,old,prices,usages)
        usage.update(detail['price_sources'])
        summary[tag]=detail
        assert a['gates'][tag]['complete']
        for name,passed in detail['tests'].items():
            prior={'above_cash':'cash','above_daily':'control','above_passive':'passive'}.get(name,name)
            assert a['gates'][tag][prior]==passed
        assert detail['common_daily_lots']+detail['substituted']+detail['added']==len(tables['Sales'][case])
        assert detail['common_daily_lots']+detail['substituted']+detail['removed']==len(old['Sales'][case])
    assert usage==Counter(a['pricing'])
    assert len(new_keys)==a['new_keys']==usage['computed']
    passed=all(all(x['tests'].values()) for x in summary.values())
    assert passed==a['numerical_pass']
    assert proof['inputs']=={'arithmetic':sha(independent),'lead':SEAL,'scheduled':sha(HERE/'critic/Scheduled.json')}
    eligible={tag for tag,results in summary.items() if all(results['tests'].values())}
    assert eligible=={'|'.join(map(str,k)) for k in proof['passed']}
    info=dict(passed=passed, cash_tests=passed,
              verified=sizes, freeze=SEAL, program=sha(HERE/'reconcile.py'),
              primary=sha(receipt), critic_freeze=sha(independent), critic_receipt=sha(report),
              critic={name:sha(HERE/'critic'/name) for name in a['files']},
              comparisons=summary, pricing=dict(usage), newly_priced=len(new_keys),
              opportunities=sha(pp), new_quote_pairs=0, proven_timely_receipts=0, accepted_for_live_use=False,
              schedule=sha(HERE/'breadth/Choices.csv'), ranks=sha(HERE/'breadth/Ranks.csv'),
              fresh_account_at_both_starts=True, files=a['files'],appointments=len(known),
              appointment_statuses=dict(counts),usage=a['usage_hash'], new_hash=a['new_hash'])
    for name,pin in a['files'].items():
        assert save(name,(HERE/'retest'/name).read_bytes(),create)==pin
    print('Agreement.json',save('Agreement.json',pack(info),create))
    print(sizes,usage,'passed',passed)
    return info


if __name__=='__main__':
    assert sys.argv[1:] in ([],['create'])
    reconcile(bool(sys.argv[1:]))

