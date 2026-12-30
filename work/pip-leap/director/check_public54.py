"""Only uses the two previously released spot handoffs, counting a flag once per public team, symbol and slot."""
from fractions import Fraction as Q
from collections import Counter
from hashlib import sha256
from datetime import datetime
import json

ALL="b9c529bd2c39e5e299420d8bda63a3ca46be3f80c9c62270a06875b3bbf04e09"
RANKED="ee10a845cac53ea65b5031c80e6e32d41bd6e4dd079b14bb1bc20784d39b6103"

def parse(blob,expected):
    assert sha256(blob).hexdigest()==expected
    return json.loads(blob,parse_float=Q)

def stats(values):
    prices=[r['value']for r in values if r['value'] is not None]
    return dict(approvals=len(values),priced=len(prices),positive=sum(p>0 for p in prices),
        mean_pp=float(sum(prices)/len(prices)) if prices else None,
        missing=len(values)-len(prices),over_ticket=sum(v['minimum']>Q('0.82')for v in values if v['minimum'] is not None))

def when(s):
    return datetime.strptime('2026 '+s,'%Y %d %b %H:%M:%S')

def verify(a,r):
    doc,book=parse(a,ALL),parse(r,RANKED)
    assert doc['source']==book['sources'] and len(doc['source'])==108
    study=doc['data']
    assert study['scheduled']==book['starts']==54
    events=study['events']
    approved={}
    deltas=[]
    times=[]
    for symbol,rows in events.items():
        for row in rows:
            i=row['slot']
            assert type(i)is int and 0<=i<54
            identity=i,row['team'],symbol
            assert identity not in approved
            assert symbol.endswith(row['quote']) and type(row['yes'])is int and 10<=row['yes']<=12
            assert row['ask']>0 and type(row['lead'])is bool
            later=row['bid']
            stamp=when(row['at'])
            times.append(stamp)
            value=None
            if later is not None:
                assert later>0
                gross=100*(Q(later)/row['ask']-1)
                value=Q(499,500)*(gross+100)-100
                assert abs(row['after']-value)<Q(1,10**9)
                assert abs(row['spot']-gross)<Q(1,10**9)
                seconds=int((when(row['next'])-stamp).total_seconds())
                assert abs(seconds-row['seconds'])<=1
                deltas.append(seconds)
            else:
                assert all(row[k] is None for k in ('seconds','next','after','spot'))
            approved[identity]=dict(row,value=value)
    assert (max(times)-min(times)).total_seconds() < 86400
    leaders={k for k,v in approved.items() if v['lead']}
    counted=set()
    for row in book['records']:
        if row['comparison']!='cash':continue
        key=row['slot'],row['category'],row['asset']
        assert key not in counted
        counted.add(key)
        v=approved[key]
        assert v['lead']
        assert (v['yes'],v['ask'],v['bid'],v['minimum'])==(row['yes'],row['ask'],row['later_bid'],row['minimum'])
    assert counted==leaders
    all_rows=list(approved.values())
    tao=[v for k,v in approved.items() if k[2]=='TAOUSDT']
    ten=[v for v in tao if v['yes']==10]
    assert all(v['team']=='ai' and v['quote']=='USDT' for v in tao)
    # Every scheduled packet has a hash, including explicit missing receipts.
    # The handoff identifies observed starts. Its events cannot prove individual no-flag starts.
    assert all(type(h)is str and len(h)==64 and set(h)<=set('0123456789abcdef')for h in doc['source'])
    assert len({(k[0],k[2])for k in approved})==len(approved)
    assert len({k[0]for k in approved})<=study['observed']<=study['scheduled']
    return dict(all_rows=stats(all_rows),leaders=stats([v for v in all_rows if v['lead']]),
        nonleaders=stats([v for v in all_rows if not v['lead']]),
        example_tao_ten=stats(ten),example_tao_all=stats(tao),tao_leaders=sum(v['lead'] for v in tao),
        tao_starts=[v['slot']+1 for v in ten],
        tao_positive_starts=[v['slot']+1 for v in ten if v['value'] is not None and v['value']>0],
        tao_unpriced_starts=[v['slot']+1 for v in tao if v['value'] is None],
        pairs=len(events),starts=study['scheduled'],observed=study['observed'],
        packets=book['observed'],populated=len({k[0]for k in approved}),
        quote_gap_seconds=[min(deltas),max(deltas)],quote_gaps_outside_900_to_1080=sum(not 900<=x<=1080 for x in deltas),
        coverage_hours_between_first_and_last_flag=(max(times)-min(times)).total_seconds()/3600,
        scope='Released starts only. No screenshot time or reconstructed missing observation. Quote gaps differ from observation receipt intervals.')
