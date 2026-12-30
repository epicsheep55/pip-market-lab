"""Publish checked supporting studies without changing Round 1 snapshots."""
from collections import Counter,defaultdict
from math import isqrt
from decimal import Decimal
import csv,io,json
import model as m
from model import ok
U=1_000_000
BOUND={
 'duration/results.json':'1ae8bfc27b04bd7b15d58754005d2583806814d2f98d253b897409d9b4bced04',
 'duration/receipt.json':'2b05f572a40e4c201e12529b4e577ce8ff3036661ee3448ea51269cb0cb0c263',
 'duration/critic/comparison.json':'b721208075b8159d9071a451c7c6292e050aba19f7f85c499b301963fc1f49fd',
 'duration/ledgers.csv':'4accff55f007cf9ae85d00fb2c8dabc078b8cfb23cfc0f70d32483200bfafd58',
 'duration/protocol.json':'26d41b7394d520ae1c68be820942666e97b9b4997fb9a9d0699c3cb81c9a613a',
 'ratchet/levels.csv':'a2f96a81c200ef6a0b46d06efac53909021a26275ba77247eefeeb7b59b3b7c2',
 'ratchet/proof.json':'927fe6e462b54d96d447b5a3fa125b06ab6f10f3280a22ca650bb1b1a81e0190',
 'ratchet/review/reference.json':'2243900ff7a9b63c9fe737a60d23ec2570997f81d417f73caae7742b503c2280',
 'income/proof.json':'9fae0e2879321c8737cb0213fe96e35647d312b32ab8a9984606a5d1394280ec',
 'fee_tests/receipt.json':'065dda973d9f36927b5f2a901496b37e4031ed4f961a634967315faa2486f269',
 'fee_tests/posthoc.json':'6f3b1eb42b30e895b710453071428e1e4f716459f4ee1b364aea8a3fffb17218'}
TESTS=('100_closed_each','outcomes_known','positive_both','beats_sol_both','positive_ex_best_both','positive_stress_later')
def dataset():
    result={}
    for k,h in BOUND.items():
        data=m.get(m.HOME/'teams'/k)
        ok(m.sha(data)==h,k)
        result[k]=data
    return result
def rows(blob):return csv.DictReader(io.StringIO(blob.decode('utf-8')))
def state(v,l,s):
    pair=(v,l)
    def known(x):return x['net']is not None
    def both(key,threshold='zero'):
        have=[x for x in pair if known(x)and x[key]is not None and (threshold=='zero'or x[threshold]is not None)]
        if any(x[key]<=(0 if threshold=='zero'else x[threshold])for x in have):return False
        return True if len(have)==2 else None
    # An incomplete window with too few closes hasn't met the observed count.
    return [min(v['n'],l['n'])>=100,all(known(x)for x in (v,l,s)),
            both('net'),both('net','hold_sol'),both('without_best'),
            None if not known(s)else s['net']>0]
def gates(data):
    audited=m.read('teams/raceaudit/receipt.json')['filters_by_arm_and_group']
    ok(len(audited)==24)
    items=[['basket','id','rule','validation_n','later_n','validation_usd','later_usd','validation_less_best_usd',
            'later_less_best_usd','later_stress_usd',*TESTS,'historical_screen','new_proof','route_proof','eligible_for_orders']]
    views=data['views']
    res={}
    for group in m.PERIODS:
        out=[]
        for i in range(12):
            v,l,s=[views[group+'/'+k][i]for k in ['validation/standard','later/standard','later/stress']]
            ref,=[t for t in audited if t['group']==group and t['id']==i+1]
            ok(v['id']==l['id']==s['id']==i+1 and l['title']==ref['label'])
            states=state(v,l,s)
            ok(all((x is True)==ref['criteria'][name] for name,x in zip(TESTS,states)))
            ok(ref['passes']==all(states))
            out.append(states)
            vals=[m.dollars(x) for x in (v['net'],l['net'],v['without_best']if v['net']is not None else None,l['without_best']if l['net']is not None else None,s['net'])]
            items.append([group,i+1,l['title'],v['n'],l['n'],*vals,*[('unresolved' if x is None else 'pass'if x else 'fail')for x in states],
                          'pass' if all(states)else 'held','missing','missing','no'])
        res[group]=out
    ok(len(items)==25 and not any(all(x)for vals in res.values()for x in vals))
    return res,m.table(items)
def longrun(blobs):
    evidence=json.loads(blobs['duration/results.json'])
    seal=BOUND['duration/protocol.json']
    ok(evidence['seal']==seal==json.loads(blobs['duration/critic/comparison.json'])['PIP20_seal'])
    grouped=defaultdict(list)
    details=[['universe','scenario','decision_utc','entry_utc','exit_hour_utc','pair','reason','principal_usd','net_usd','settled_usd']]
    for x in rows(blobs['duration/ledgers.csv']):
        key=x['universe']+'/'+x['scenario']
        grouped[key].append(x)
    ok(len(grouped)==12 and sum(map(len,grouped.values()))==1789)
    runs={}
    for group in ('all','omit_ZEC'):
        for cost,_,charge in m.CASES:
            key=group+'/'+cost
            item=evidence['rules'][group][cost]
            positions=grouped[key]
            cash=peak=m.START
            draw=0
            previous=0
            record=[]
            by_asset=Counter()
            for row in positions:
                sym=row['symbol']
                reason=row['reason']
                decision,entry,exit,principal,net,end=[int(row[k])for k in ('decision','entry','exit','principal','pnl','cash')]
                ok(len(sym)>4 and sym.endswith('USDT') and sym.isalpha() and sym.isupper())
                ok(previous<decision and decision+3600==entry<=exit<=entry+96*3600)
                ok(reason in ('time','stop') and (reason=='stop'or exit==entry+96*3600))
                ok(group=='all'or sym!='ZECUSDT')
                ok(principal==min(620000, ((min(820000,cash//10)-2*charge)//10000)*10000) and principal>=420000 and cash+net==end)
                by_asset[sym]+=net
                previous=exit;cash=end;peak=max(cash,peak);draw=max(draw,peak-cash)
                record.append([exit,cash,sym,net,reason,principal])
                details.append([group,cost,m.iso(decision),m.iso(entry),m.iso(exit),sym,reason,*map(m.dollars,(principal,net,end))])
            ok(item['ending']==cash and item['net']==cash-m.START and item['closed_positions']==len(record))
            ok(item['max_drawdown']['absolute']==draw and item['asset']['all']==dict(by_asset))
            ok(item['winners']==sum(q[3]>0 for q in record))
            deltas=sorted([q[3]for q in record],reverse=True)
            ok(item['without_best']==item['net']-deltas[0])
            runs[key]=dict(positions=record,net=item['net'],win=item['winners'],dd=draw,
                separate=item['nonoverlap_history_through_exit'],minus1=item['without_best'],minus2=item['net']-sum(deltas[:2]),
                sol=evidence['reference'][cost]['SOL_net'],negative=item['rolling_aligned']['negative'],
                worst=item['rolling_daily']['worst']['net'],aligned=item['rolling_aligned']['intervals'],
                best=item['asset']['best'],by_asset=dict(by_asset))
    info=runs['all/standard']
    ok(len(info['positions'])==154 and info['minus2']==-188575 and info['net']==1014741 and info['separate']==55)
    return runs,m.table(details)
def split(h):
    ok(type(h)is int and h>=8*U)
    return {'no_split':h,'immediate':isqrt(8*U*h),'delayed':min(h,isqrt(16*U*h)),
            'marginal20':h if h<=16*U else 16*U+(h-16*U)//5,
            'example_fit':h if h<=16*U else 16*U+(h-16*U)*17//42 if h<=100*U else 50*U+(h-100*U)//18}
def levels(blobs):
    table=defaultdict(dict)
    for row in rows(blobs['ratchet/levels.csv']):
        h,g,locked,dropped,idle=[int(U*Decimal(row[k]))for k in ('high','growth','locked','after_total_growth_loss','surplus')]
        r=row['policy']
        ok(split(h)[r]==g and g+locked==h and locked==dropped and idle==0)
        ok(r not in table[h])
        table[h][r]=g
    ok(len(table)==9 and all(len(row)==5 for row in table.values()))
    return [[h,table[h]]for h in sorted(table)]
def extend(data):
    blobs=dataset()
    data['screens'],record=gates(data)
    data['longer'],ledger=longrun(blobs)
    data['levels']=levels(blobs)
    return {'Review.csv':record,'Long-hold.csv':ledger,'Splits.csv':blobs['ratchet/levels.csv']}
