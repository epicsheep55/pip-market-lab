"""Descriptive checks on the already frozen PIP-59 ledgers, without changing qualification."""
from collections import Counter
from datetime import UTC,datetime
import csv
import json
from freeze59 import HERE, seal, sha, require, record


def rows(label):
    with (HERE/'results'/(label+'.csv')).open(encoding='ascii',newline='') as f:
        yield from csv.DictReader(f)


def utc(t):
    return datetime.fromtimestamp(int(t),UTC).isoformat() if t else None


def readout():
    path = HERE/'results'/'receipt.json'
    review = HERE/'review'/'receipt.json'
    lead = json.loads(path.read_bytes())['sealed']
    independent = json.loads(review.read_bytes())['details']
    require(lead['code']==seal() and sha(path)==independent['lead'],'replay')
    require(independent['singles']==lead['result']['original_controls'],'standalone controls')
    require(len(lead['files'])==len(independent['rows'])==10, 'scope')
    for name,data in lead['files'].items():
        target = path.parent/name
        require(sha(target)==data['sha256'],'source '+name)
        with target.open(encoding='ascii',newline='') as fp:
            counts = csv.reader(fp)
            width = len(next(counts))
            n = 0
            for row in counts:
                n += 1
                require(len(row)==width, 'columns')
        require(n==data['rows']==independent['rows'][target.stem]
                and n*width==independent['fields'][target.stem], 'review '+name)
    cases = list(rows('cases'))
    success = [{k:r[k] for k in ('plan','window','scenario','sales','net')}
               for r in cases if r['net'] and int(r['net'])>0]
    missing = Counter((p['missing'],utc(p['unpriced_at'])) for p in rows('passive') if not p['net'])
    active = {(r['plan'],r['scenario']):r for r in cases if r['window']=='full'}
    reports = {}
    for plan in ('one','two','three'):
        r = active[plan,'standard']
        sales = [t for t in rows('trades') if t['plan']==plan and t['scenario']=='standard']
        full = [t for t in sales if t['window']=='full']
        halves = [t for t in sales if t['window']!='full']
        def identifiers(events,fields):
            result = {tuple(e[k] for k in fields.split()) for e in events}
            require(len(result)==len(events),'duplicate report sale')
            return result
        def repeat(fields):
            return len(identifiers(full,fields)&identifiers(halves,fields))
        n = len(full)
        require(n==int(r['sales']),'sale count')
        reports[plan] = dict(full_sales=n,reset_sales=len(halves),
            repeated_clock_symbol=repeat('entry exit symbol'),
            repeated_exact=repeat('entry exit symbol stake reason net'),
            ticket_below_62=sum(int(t['stake'])<620000 for t in full),
            ticket_min=min(int(t['stake']) for t in full),
            return_percent=round(int(r['net'])/80000,6),
            loss_cents_per_dollar_day=round(-2400*int(r['net'])/int(r['stake_hours']),8),
            overlap_percent=round(100*int(r['overlap_sales'])/n,6),
            pct_pairs_both_lose=round(100*int(r['both_lost_pairs'])/int(r['overlap_pairs']),6)
                                if int(r['overlap_pairs']) else None,
            close_100=utc(r['close_100']),peak=utc(r['peak_time']))
    def relevant(r):
        return r['plan']=='three' and r['window']=='full'
    final = {}
    for name,fixed in [('standard',3100),('stress',6200),('lower',310),('sale15',3100)]:
        t = [s for s in rows('trades') if relevant(s) and s['scenario']==name][-1]
        end = int(t['exit'])
        later = [o for o in rows('admissions') if relevant(o) and o['scenario']==name
                 and int(o['decision'])>end]
        min_cash = (420000+2*fixed)*10
        require(active['three',name]['cash']==t['cash'],'last cash')
        final[name] = dict(minimum_cash=min_cash,final_cash=int(t['cash']),last_sale=utc(end),
                           blocked=int(t['cash'])<min_cash,
                           later_too_small=sum(o['reason']=='too_small' for o in later))
    matches = [e for e in rows('events') if relevant(e) and e['scenario']=='standard' and e['bought']
               and e['sold']]
    for e in matches:
        require(int(e['before'])-int(e['debit'])==int(e['after_buys'])==
                int(e['after'])-int(e['credit']),'cash chronology')
    first = dict(matches[0])
    first['utc'] = utc(first['utc'])
    three,one = active['three','standard'],active['one','standard']
    delta = {k:int(three[k])-int(one[k]) for k in ('net','raw','friction','sales','disjoint')}
    require(delta['raw']-delta['friction']==delta['net'],'difference')
    return dict(lead=sha(path),independent=sha(review),code=sha(HERE/'readout.py'),
                independent_fields=sum(independent['fields'].values()),profitable=success,
                unknown_passive=[dict(symbol=s,first_gap=t,cases=n) for (s,t),n in missing.items()],
                standard=reports,three_minus_one=delta,final_liquidity=final,
                purchase_sale_batches=len(matches),first_purchase_and_sale_hour=first)


if __name__=='__main__':
    print(record(HERE/'readout.json',readout(),True))
