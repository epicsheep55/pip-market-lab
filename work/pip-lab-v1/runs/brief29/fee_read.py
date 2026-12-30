"""Descriptive analysis of saved public watch-only indicators. No external actions."""
from collections import Counter
from datetime import datetime,timezone,timedelta
from decimal import Decimal as D
from pathlib import Path
from statistics import median
import json,hashlib,sys
HERE=Path(__file__).resolve().parent
APP=HERE.parents[3]/'outputs'/'crypto_consensus'
IL=timezone(timedelta(hours=2))
def stamp(t):return datetime.fromtimestamp(t,IL).isoformat(timespec='seconds')
start,end=1798562874,1798570385
def analyze():
    src=APP/'runtime'/'mainnet'
    events=[]
    for f in src.glob('decisions*.jsonl'):
        assert f.parent==src and f.resolve()==f
        for line in f.read_bytes().splitlines(keepends=True):
            assert line.endswith(b'\n')
            row=json.loads(line)
            if start<=row['at']<end:events.append(row)
    events.sort(key=lambda r:r['at'])
    assert len(events)==667 and events[0]['at']-start<30 and end-events[-1]['at']<2
    assert len(set((r['cycle'],r['mint'])for r in events))==len(events)
    counts=Counter()
    plans=[]
    for r in events:
        assert r['reference_only'] and r['roster']=='flip12-v1'
        assert not r['entered'] and not r['approved'] and len(r['votes'])==12
        assert 'MACRO_CHIEF'in r['vetoes']
        if r['quote_status']!='Two-way quote checked':
            counts['outside']+=1
            continue
        c=r['evidence']
        p=r['plan']
        assert p['gas_usd']==.02 and c['quote_usdc_price'] is None
        assert D(str(p['amount']))*1000000==c['entry_quote_raw']
        assert c['quote_full'] is True and c['entry_quote_raw']>0 and c['return_quote_raw']>0
        mac,=[v for v in r['votes'] if v['agent']=='MACRO_CHIEF']
        if D(str(c['impact_pct']))>1:
            assert mac['reason'].startswith('Impact ')
            counts['impact']+=1
            continue
        assert mac['reason']=='Entry and immediate exit could cost over 5% before rent'
        counts['roundtrip']+=1
        debit=D(c['entry_quote_raw'])
        minimum=D(c['return_quote_raw'])
        plans.append((debit,minimum,r['sniper_trigger']=='Entry trigger met',r['mint']))
    assert sum(counts.values())==len(events)
    versions={}
    for fee in (20000,3100,0):
        after=[(amount,proceeds-2*fee,meets,symbol)for amount,proceeds,meets,symbol in plans]
        passing=[x for x in after if x[1]*100>=x[0]*95]
        loss=[(debit-net)*100/debit for debit,net,*_ in after]
        versions[str(fee)]=dict(meet_cost=len(passing),meet_chart_and_cost=sum(t[2]for t in passing),
                                distinct_cost=len({t[3]for t in passing}),
                                distinct_chart_and_cost=len({t[3]for t in passing if t[2]}),
                                median_loss_pct=str(round(median(loss),3)),
                                positive_immediate=sum(t[1]>t[0]for t in after))
    return dict(first=stamp(events[0]['at']),last=stamp(events[-1]['at']),start=stamp(start),end_exclusive=stamp(end),
        reviews=len(events),approvals=0,entries=0,top=max(r['yes']for r in events),distinct_assets=len({r['mint']for r in events}),
        two_way=counts['impact']+counts['roundtrip'],outcomes=counts,chart_after_impact=sum(t[2]for t in plans),
        assumed_USD_per_USDC=1,fee_per_side_in_millionths=versions,
        files={name:hashlib.sha256((APP/name).read_bytes()).hexdigest()for name in ['agents/proof.py','agents/trade.py','core/models.py']})
if __name__=='__main__':
    assert sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode and sys.version_info[:2]==(3,12) and __debug__
    b=(json.dumps(analyze(),indent=2,sort_keys=True)+'\n').encode()
    p=HERE/'AfterRestart.json'
    if sys.argv[1:]==['--record']:
        with p.open('xb')as f:f.write(b)
    assert p.read_bytes()==b
    print(b.decode())
