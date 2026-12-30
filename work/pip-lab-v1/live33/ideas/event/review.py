"""Verify the single booked event from settled-balance changes, without using prices."""
from collections import defaultdict
import csv
from datetime import datetime, timedelta
from decimal import Decimal as D
from hashlib import sha256
import json
from pathlib import Path
import sys

BASE = Path(__file__).resolve().parents[1]
OLD = BASE.parents[1] / 'relay128/ideas'
CHALLENGE = BASE.parent / 'challenge'
SCOPE = 'ae680c588f2c47f45cfa6b4a66458747cb9f07a4c32bf7db341af3912eabb442'
RUN = 'a04a449f67fe1ad71676eca3209532460bf139326c55b997b28f6db856e92562'
RELEASE = '9bddd56f5e683317c2ffa940a168661cac9bae0c13c821f2c3a12a880089f974'
MATCH = '25e4f1f8bbd04bcdcb528f83896e6827d6711aeeff094ee59815e9cecf4b5e9f'
EVENT = '2025-10-08T18:00Z'
K,B = 'kucoin', 'binance'
FEEDS = (K,B)


def hashed(path, receipt):
    data = path.read_bytes()
    assert sha256(data).hexdigest() == receipt, str(path)
    return data


def records(path, receipt):
    return csv.DictReader(hashed(path, receipt).decode('utf-8-sig').splitlines())


def inputs():
    hashed(BASE/'event/Scope.md', SCOPE)
    current = json.loads(hashed(BASE/'Run.json',RUN))
    previous = json.loads(hashed(OLD/'Result.json',RELEASE))
    external = json.loads(hashed(CHALLENGE/'Agreement.json',MATCH))
    assert external['complete'] and external['matched']==16 and external['all_purchase_terms_matched']
    assert external['all_durations_matched'] and not external['missing'] and not external['unresolved']
    for name in ('Results.csv','Sales.csv','Reviews.csv'):
        assert current['files'][name]==external['inputs']['live33/ideas/'+name]
    prices = {}
    for row in records(BASE/'Results.csv',current['files']['Results.csv']):
        k = row['window'],row['signal'],row['execution'],row['micro']
        assert k not in prices and row['missing']==row['unresolved']=='0'
        prices[k] = D(row['cash'])
    assert len(prices)==16
    calendars = {(r['feed'],r['decision']):(r['symbol'],r['hours'])
                 for r in records(OLD/'breadth/Schedule.csv',previous['files']['breadth/Schedule.csv'])}
    tables = []
    for name in ('Reviews.csv','Sales.csv'):
        log = defaultdict(dict)
        for base, doc in ((OLD,previous),(BASE,current)):
            for r in records(base/name,doc['files'][name]):
                s,x = (r['feed'],)*2 if base==OLD else (r['signal'],r['execution'])
                assert (s==x)==(base==OLD)
                k = r['window'],s,x,r['micro']
                when = r['decision']
                sym,h = calendars[s,when]
                assert r['symbol']==sym and r.get('hours',h)==h and when not in log[k]
                log[k][when] = dict(r, hours=h)
        assert log.keys()==prices.keys()
        tables.append(log)
    return prices,*tables


def audit():
    totals,reviews,sales = inputs()
    close = {}
    changes = {}
    for k,rows in sales.items():
        balance = D(8)
        assert list(rows)==sorted(rows)
        for t,r in rows.items():
            assert reviews[k][t]['status']=='bought'
            close[k,t] = balance
            settled = D(r['settled'])
            changes[k,t] = settled-balance
            assert changes[k,t]==D(r['net'])==D(r['credit'])-D(r['debit'])
            balance = settled
        assert balance==totals[k]
        if k[0]=='restart':
            assert EVENT not in rows and EVENT not in reviews[k]
        else:
            assert rows[EVENT]['symbol']=='ZEC' and rows[EVENT]['hours']=='72'
            assert rows[EVENT]['entry']=='2025-10-08T19:00Z'
    out=[]
    for s in FEEDS:
        for m in ('0','200'):
            left,right = pairs = [('full',s,x,m) for x in FEEDS]
            first,last = sorted(sales[k][EVENT]['exit'] for k in pairs)
            assert first==sales[right][EVENT]['exit'] and sales[right][EVENT]['reason']=='stop'
            assert last==sales[left][EVENT]['exit'] and sales[left][EVENT]['reason']=='time'
            exposed = [t for t in reviews[left] if first<t<=last]
            assert exposed==[t for t in reviews[right] if first<t<=last]
            names = [t for t in exposed if reviews[right][t]['symbol']]
            changed = sum(reviews[left][t]['status']!=reviews[right][t]['status'] for t in exposed)
            buys = [t for t in exposed if t in sales[right]]
            after = [{t for t in sales[k] if t>last} for k in pairs]
            common = set.intersection(*after)
            def diffs(name):
                return sum(sales[left][t][name]!=sales[right][t][name] for t in common)
            assert not diffs('hours') and not diffs('symbol')
            cents = min(close[k,t] for k,times in zip(pairs,after) for t in times)
            gap = totals[left]-totals[right]
            event = changes[left,EVENT]-changes[right,EVENT]
            rest = sum(changes[left,t] for t in sales[left] if t!=EVENT)-sum(
                      changes[right,t] for t in sales[right] if t!=EVENT)
            assert gap==event+rest
            margin = cents - abs(event) - D('6.20')
            assert margin>0
            out.append(dict(signal=s,micro=m,gap=gap,event=event,rest=rest,percent=100*event/gap,
                 release=first,normal=last,reviews=exposed,nominees=names,status_changes=changed,
                 purchases=buys,later_matched=len(common),later_unmatched=len(set.symmetric_difference(*after)),
                 exit_differences=diffs('exit'),unit_differences=diffs('units'),cap_differences=diffs('cap'),
                 prior_cash_min=cents,cap_margin=margin))
    return out


if __name__=='__main__':
    assert __debug__ and sys.version_info[:2]==(3,12) and sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode
    for outcome in audit():
        print(json.dumps(outcome,default=str))
