"""Verify the historical read from anonymous files alone. Never imports the scanner."""
import json,sys,re,runpy
from pathlib import Path
from hashlib import sha256
from datetime import datetime,timezone
HOME=Path(__file__).resolve().parent
ONE=HOME/'one'
ROLES={'WHALE_TRACKER','DEV_WATCHER','RUG_GUARD','X_SENTIMENT','VOLUME_ANALYST','LIQUIDITY_WARDEN','TG_SCANNER','MIGRATION','POSITION_SIZER','SNIPER_EXEC','EXIT_MANAGER','MACRO_CHIEF'}
def digest(p):
    assert p.is_file() and not p.is_symlink()
    return sha256(p.read_bytes()).hexdigest()
def load(n):
    p=ONE/n
    raw=p.read_bytes()
    assert len(raw)<600_000 and not re.search(rb'"[a-zA-Z0-9]{32,44}"',raw)
    assert all(k not in raw for k in (b'inputMint',b'outputMint',b'ammKey',b'requestId',b'quoteId',b'cookie',b'swapTransaction'))
    return json.loads(raw)
def instant(t):return datetime.fromtimestamp(t/1e6,tz=timezone.utc).isoformat()
def verify(pin):
    assert digest(ONE/'Outcome.json')==pin
    a,b,c=map(load,['Research.json','Observations.json','Outcome.json'])
    assert not any(x['synthetic'] for x in (a,b,c))
    assert a['authority'] is False and b['unfunded'] is True
    assert a['screens']==1 and a['bps']==74 and a['reference_micro']==500000
    assert a['orders']==b['orders']==c['orders']==c['eligible_sales']==c['market_credit']==c['price_credit']==c['cost_credit']==0
    assert c['actual_charges'] is None and a['network_retries']==0
    assert a['sealed_us']<a['start_us'] and a['until_us']-a['start_us']==30_000_000
    assert c['protocol']==b['protocol']==digest(ONE/'Research.json') and c['observations']==digest(ONE/'Observations.json')
    assert re.fullmatch('run[0-9]{2}',a['pass_name'])
    proof=HOME/a['pass_name']/'Pass.json'
    assert digest(proof)==a['pass_sha256'] and json.loads(proof.read_bytes())['code']==a['protocol']
    assert all(digest(HOME/k)==h for k,h in a['protocol'].items())
    assert len(b['cuts'])<=1 and len(b['discovery'])<=1
    if b['cuts']:
        assert digest(ONE/'Cut01.json')==b['cuts'][0]['digest'] and load('Cut01.json')['previous']==b['protocol']
    for r in b['requests']:
        assert a['start_us']<=r['us']<=r['send_us']<a['until_us']
        if r['kind']!='price':
            assert r['kind'] in ('entry','sale') and r['bps']==74 and r['method']=='order'
            if r['kind']=='entry':assert r['amount']==500000
    for l,r in zip(b['requests'],b['requests'][1:]):
        assert min(r['send_ns']-l['send_ns'],r['send_wall_ns']-l['send_wall_ns'])>=2_125_000_000
    assert b['counts'].get('entry',0)==c['entry_requests']<=3 and b['counts'].get('sale',0)==c['sale_requests']<=c['entry_requests']
    votes=b['full_ballots']
    reasons=[d.get('reason','unavailable') for d in b['diagnostics']]
    readings=[]
    for i,x in enumerate(votes):
        assert x['slot']==i+1 and (x['asset'],x['pool'])==(2*i+1,2*i+2)
        assert x['faults']==0 and x['approved'] is False
        assert len(x['ballot'])==12 and {r['agent'] for r in x['ballot']}==ROLES
        assert all(r['vote'] in ('YES','NO') and re.fullmatch('[0-9a-f]{64}',r['reason_sha256']) for r in x['ballot'])
        yes={r['agent'] for r in x['ballot'] if r['vote']=='YES'}
        assert len(yes)==x['tally']==x['checked']['yes']<=9 and set(x['vetoes'])=={'RUG_GUARD','MACRO_CHIEF'}-yes
        assert x['amount']==x['checked']['amount']==b['diagnostics'][i]['target_10'] and x['reference_budget_micro']==10_000_000
        assert x['size_eight']==b['diagnostics'][i]['target_8']
        if x['leg_verified']:
            pair=[p for p in b['requests'] if p['slot']==x['slot']]
            assert [p['kind'] for p in pair]==['entry','sale']
            leg=b['details'][i]
            assert leg['reviewed_legs']['entry']['minimum']==pair[1]['amount']==leg['entry_minimum']
            assert x['immediate']['gross_minimum_micro']==leg['reviewed_legs']['sale']['minimum']
        readings.append(dict(slot=x['slot'],yes=x['tally'],reference_micro=x['amount'],size_eight_micro=x['size_eight'],
                    vetoes=x['vetoes'],migration='MIGRATION'in yes,reason=reasons[i],both_quotes=x['leg_verified']))
    if c['verified_review']:
        p=c['check']
        assert c['hold'] is None and b['halt'] is None
        assert digest(ONE/'Ordered.json')==p['snapshot'] and digest(ONE/'Reviewed.json')==p['review']
        sample,r=load('Ordered.json'),load('Reviewed.json')
        for i,stage in enumerate(['seal_ns','decision_ns','after_ns','completed_ns']):
            t=p[stage]
            assert t[0]>=a['until_us']*1000 and (not i or (t[0]>=last[0] and t[1]>=last[1]))
            last=t
        assert len(sample['rows'])==len(votes)==b['discovery'][0]['health']['ranked']
        assert b['discovery'][0]['health']['state']=='selected'
        for rec,item in zip(sample['rows'],votes,strict=True):
            assert rec['at_ms']==item['at_ns'][0]//1_000_000
            assert rec['asset']==item['asset'] and rec['pool']==item['pool']
            assert rec['market_ms']==item['original_market'] and rec['migration_ms']==item['migration']
            assert rec['veto']==bool(item['vetoes'])
            support={m['agent']:m['vote'] for m in item['ballot']}
            assert all(v['vote']==support[v['agent']] for v in rec['votes'])
        review=runpy.run_path(str(HOME/'../../market/fifty/independent.py'))['verify']
        assert r==review((ONE/'Ordered.json').read_bytes(),r['reviewed_ms'],synthetic=False)
        assert c['selected']==r['accepted_index'] and c['market_matches']==len(r['matching'])
        assert c['prices_verified']==sum(x['leg_verified'] for x in votes)
    else:
        assert c['hold'] and c.get('selected') is None and c['market_matches']==c['prices_verified']==0
    return dict(digests={p.name:digest(p) for p in sorted(ONE.glob('*.json'))},
              start=instant(a['start_us']),end=instant(a['until_us']),source=b['discovery'],
              hold=c['hold'],rows=readings,diagnostic_reasons=reasons,
              candidates=len(b['cycle'].get('rows') or []),readers_agree=c['verified_review'],
              entry_checks=c['entry_requests'],reverse_checks=c['sale_requests'],
              proposed_fifty=sum(r['reference_micro']==500000 for r in readings),pairs=c['prices_verified'],
              market_selected=c.get('selected'),requests=b['counts'],transport=b['codes'],
              observed_cost=None,market_credit=0,qualifying_sales=0,orders=0)
if __name__=='__main__':
    assert sys.version_info[:2]==(3,12) and sys.flags.no_site and sys.flags.isolated and sys.dont_write_bytecode and __debug__
    action,pin=sys.argv[1:]
    assert action in ('record','check')
    data=verify(pin)
    out=HOME/'Summary.json'
    raw=(json.dumps(data,sort_keys=True,ensure_ascii=True,indent=1)+'\n').encode('ascii')
    if action=='record':
        with out.open('xb') as f:f.write(raw)
    assert out.read_bytes()==raw
    print(json.dumps({k:v for k,v in data.items() if k not in ('digests','transport','requests')},sort_keys=True))
