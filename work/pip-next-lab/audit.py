"""Frozen public-market replay. Reproduces order effects and fee checkpoints without execution."""
from pathlib import Path
import json, sys, hashlib, itertools, time, math
from collections import Counter,defaultdict
from decimal import Decimal as D
from dataclasses import replace
from statistics import mean,median
from datetime import datetime,timezone
root=Path(__file__).resolve().parent
sys.path.insert(0,str(root.parent/'pip-next'))
from core.models import Candidate,Plan
from agents.strength import MARKET,ORIGINAL,warning
from agents.market import ENTRY_READY
from agents.proof import recent_sale,quoted_costs,migration_problem,route_risk,quote_problem
from agents.risk import rug_issues
from core.opportunities import quote_order,trigger
from dashboard.approval_archive import _approved
from dashboard.approval_prices import _range,_changes,_market
from dashboard.observations import _price
from dashboard.server import _scan
from data.cost_preview import cost_preview
from core.storage import fingerprint

def data():
    file=(root/'frozen.jsonl').read_bytes()
    meta=json.loads((root/'frozen_meta.json').read_bytes())
    assert hashlib.sha256(file).hexdigest()==meta['sha256']=='679af4e3cacf0a2146c1610c3cbd417b9d0358dc92998fbe4406f9e6d870b2b5'
    records=[json.loads(line) for line in file.splitlines()]
    assert len(records)==meta['count'] and all(fingerprint(x['evidence'])==x['evidence_hash'] for x in records)
    assert all(x['at']<=y['at'] for x,y in zip(records,records[1:]))
    anchors=[]
    _approved(file,_scan,meta['cut'],capture=lambda row,point:anchors.append((row,point)))
    assert len(anchors)==meta['approvals']
    return records,meta,list(reversed(anchors))

def utc(t):return datetime.fromtimestamp(t,timezone.utc).strftime('%Y-%m-%d %H:%M:%S')
def tab(records,meta,anchors):
    # Cycle start time was not logged for these quotes. Use earliest review time
    # in each cycle across both queues as the same timing proxy. Include no new warnings.
    group=Counter()
    for cycle,rows in itertools.groupby(records,key=lambda x:x['cycle']):
        block=list(rows)
        if not all(x['roster']==MARKET and x.get('reference_only') is False and not x.get('faults') for x in block):continue
        key=block[0]['at']
        tokens=[Candidate(**r['evidence']) for r in block]
        old=quote_order(tokens,set(),key)
        new=quote_order(tokens,set(),key,market=True)
        assert set(old)==set(new)==set(range(len(tokens)))
        # Same set of market evidence. This is not a backfilled holder/risk vote or route.
        def viable(i):
            c=tokens[i]
            return not rug_issues(c,key) and recent_sale(c,key) and c.migration_verified is not False
        def front(i):
            c=tokens[i]
            return viable(i) and trigger(c)==ENTRY_READY and not migration_problem(c,key) and not warning(c)
        before=[i for i in old if viable(i)]
        after=[i for i in new if viable(i)]
        group['market_batches']+=1
        group['market_reviews']+=len(tokens)
        group['multi_eligible']+=len(before)>=2
        group['queue_reordered']+=before!=after
        group['has_chart_and_migration']+=int(any(map(front,after)))
        group['mixed']+=int(any(map(front,after)) and not all(map(front,after)))
        for tag,q in [('old',before),('new',after)]:
            group[tag+'_ready_first']+=int(bool(q) and front(q[0]))
            group[tag+'_ready_top_two']+=sum(map(front,q[:2]))
            group[tag+'_approved_first']+=int(bool(q) and block[q[0]]['approved'])
            group[tag+'_saved_approvals_in_two']+=sum(block[i]['approved'] for i in q[:2])
        if any(map(front,after)):
            assert front(after[0])
    by_key=defaultdict(list);freq=Counter()
    for r in records:
        p=_price(r,meta['cut'],r['roster'])
        if p and (k:=_market(r,p)):by_key[k].append(p)
        if r['roster']!=MARKET or r['reference_only']:continue
        c=Candidate(**r['evidence']);plan=Plan(**r['plan'])
        if c.quote_usdc_price is None or quote_problem(c,plan,r['at']):
            freq['no_complete_bound_pair']+=1
        else:
            freq['bound_pair']+=1
            if not route_risk(c,plan,r['at']):freq['under_impact_and_cost_caps']+=1
            if (z:=cost_preview(c,plan,r['at']).get('cost_preview')):
                freq['measured']+=1
                if z['loss_pct']<=4.75:freq['under_475']+=1
                if z['loss_pct']<=5:freq['under_500']+=1
    decisions=[];clock={};seen=set();prior={}
    for a,p in anchors:
        assert a['roster']==MARKET and a['event']=='approval'
        identity=_market(a,p)
        others=by_key[identity];c=Candidate(**a['evidence']);plan=Plan(**a['plan'])
        cost=cost_preview(c,plan,a['at'])['cost_preview']
        debit,net,fee=quoted_costs(c,plan)
        assert cost['usdc_price'] is not None and 0 < debit < 830000 and p.reviewed==a['at']
        prev={}
        for t in others:
            if p.at-3600<=t.at<p.at and t.reviewed<p.reviewed:
                prev[t.at]=t.price if prev.get(t.at,t.price)==t.price else None
        closes=[D(str(prev[t]))for t in sorted(prev)if prev[t] is not None][-3:]
        # Declining a review is distinct from avoiding a trade. No trade was filled.
        base=not route_risk(c,plan,a['at'])
        c1=400*net>=381*debit
        c2=300*D(str(p.price))<103*sum(closes) if len(closes)==3 else None
        c3=(p.at-clock.get(p.mint,-1e6))>=10800
        if base and c3:clock[p.mint]=p.at
        marks=_changes(others,p,meta['cut'])
        rge=_range(others,p,meta['cut'])
        decisions.append(dict(symbol=p.symbol,cycle=a['cycle'],at_utc=utc(p.reviewed),yes=a['yes'],amount=plan.amount,
                     debit=float(debit/1_000_000),net=float(net/1_000_000),fees=float(fee/1_000_000),
                     gap=cost['loss_pct'],recovery=cost['recovery_pct'],base=base,c1=c1,c2=c2,c3=c3,
                     points=rge,marks=marks,observations=len(closes)))
        seen.add(p.mint)
    subset=[d for d in decisions if d['base']]
    tests={q:dict(keep=sum(v[q] is True for v in subset),skip=sum(v[q] is False for v in subset),
                  unresolved=sum(v[q] is None for v in subset)) for q in ('c1','c2','c3')}
    return dict(meta=meta,queue=dict(group),rates=dict(freq),distinct_mints=len(seen),
                records=decisions,tests=tests,start=utc(meta['start']),end=utc(meta['stop']))
if __name__=='__main__':
    z=tab(*data())
    out=json.dumps(z,indent=2,allow_nan=False,sort_keys=True)+'\n'
    f=root/'audit.json'
    if f.exists(): assert f.read_text('utf8')==out
    else:
        with f.open('x',encoding='utf8',newline='\n')as log:log.write(out)
    for k in ['queue','rates','tests','distinct_mints','start','end']:print(k,z[k])
    for r in z['records']:print(r['symbol'],r['cycle'],r['base'],round(r['gap'],4),round(r['recovery'],4),[r[k] for k in ('c1','c2','c3')])
