"""Verify the amounts and the unmet milestone separately from a stock replay."""
from hashlib import sha256
from pathlib import Path
from types import SimpleNamespace
from itertools import product
import runpy,sys,json
H=Path(__file__).resolve().parent
LAB=H.parents[2]
BASE=LAB/'live33/fixed/operator'
def check(x):
    if not x:raise ValueError('evidence changed')
def read(f,h):
    b=f.read_bytes()
    check(sha256(b).hexdigest()==h)
    return json.loads(b)
def analyze():
    freeze=read(BASE/'trial04.json','7a44529f316da0eff425c6e18678a4247f873781fe2b56b9747586b1655cef7e')
    for key in ['core/__init__.py','core/limits.py','core/models.py','agents/__init__.py',
                'agents/common.py','agents/proof.py','agents/trade.py']:
        check(sha256((BASE/'trial04'/key).read_bytes()).hexdigest()==freeze[key])
    fp=LAB/'progress50/evidence/round35/gate.py'
    check(sha256(fp.read_bytes()).hexdigest()=='3e0abedbdac9b2461859f3b84b563435ba97c65ba4cee5823727a136f2ec19a6')
    gate=runpy.run_path(str(fp))
    blocks={k:list(gate['blocked_by'](k))for k in ('macro_chief','rug_guard','migration','exact_500000','complete_expenses')}
    check(blocks==dict(macro_chief=[2,3,4],rug_guard=[2,3,4],migration=[2,3,4],
                       exact_500000=[3,4],complete_expenses=[4]))
    sys.path.insert(0,str(BASE/'trial04'))
    from agents.trade import make_plan
    from core.models import APPROVALS,VETOES
    check(APPROVALS==10 and VETOES=={'RUG_GUARD','MACRO_CHIEF'})
    check(all(Path(mod.__file__).resolve().is_relative_to(BASE/'trial04') for name,mod in sys.modules.items()
              if name.split('.')[0] in ('core','agents')))
    check(not any(k.split('.')[0]=='live' for k in sys.modules))
    ref=dict(equity=10.,cash=10.,budget=10.,funded=False,reference_only=True,
             authorized=False,connected=False,armed=False,risk_mode='fixed')
    arithmetic=dict(ref,equity=8.,cash=7.40,capital=8.,capital_exact='8.00',funded=True,
                    risk_mode='balance_no_pause',halt_policy='no_pause')
    records=[]
    for depth,large,vol in product((25000,49999,50000,99999,100000),(None,2,3),(0,12,13)):
        x=SimpleNamespace(liquidity_usd=depth,whale_wallets=large,volatility_pct=vol,
                          btc_change_pct=0,sol_change_pct=0,source='live')
        observed=[round(100*make_plan(x,b).amount) for b in (ref,arithmetic)]
        tier=0 if vol>12 or depth<50000 else 2 if depth>=100000 and large==3 else 1
        check(observed==[[50,40],[75,60],[100,80]][tier])
        records.append(observed)
    counts=[dict(reference_cents=a,native_cents=b,controls=records.count([a,b])) for a,b in sorted(set(map(tuple,records)))]
    d=read(BASE/'study/one/Detail.json','a409dfc27a460d6098d73dc199f7bf66770ffb05c2e71d6f91f67dc5c8b4270f')
    o=read(BASE/'study/one/Observations.json','fcf6386d1c9855cda1f732c2bddd09c509cc4ff65e0e98b8c87d364438cd4cb3')
    attempts=[]
    scan={(a['position'],a['slot']):a for a in d['diagnostics']}
    check(len(scan)==len(d['diagnostics'])==36)
    for p in o['cycles']:
        for row in p['rows']:
            point=(p['position'],row['slot'])
            meta=scan[point]
            a=row['attempt']
            if a is None:continue
            check(a['amount']==row['amount'] and a['event']=='entry_refused')
            votes={k:meta['votes'][k] for k in ['RUG_GUARD','MACRO_CHIEF','MIGRATION']}
            attempts.append(dict(position=point[0],slot=point[1],quoted_request=a['amount'],
                                 example_eight=meta['target_8'],method=a['method'],requested_bps=a['bps'],
                                 event=a['event'],votes=votes))
    exact=[a for a in attempts if a['quoted_request']==500000 and a['method']=='order']
    check(len(attempts)==5 and len(exact)==1 and exact[0]['requested_bps']==74 and
          exact[0]['example_eight']==400000 and exact[0]['votes']==
          {'MIGRATION':True,'MACRO_CHIEF':False,'RUG_GUARD':True})
    return dict(coverage=blocks,controls=len(records),tiers=counts,attempts=attempts,
                orders=0,paper_sales=0,gate_change=0,active_wallet_evidence=False)
if __name__=='__main__':
    check(sys.version_info[:2]==(3,12) and sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode)
    out=(json.dumps(analyze(),indent=1,sort_keys=True)+'\n').encode()
    if sys.argv[1:]==['save']:
        with (H/'Sizes.json').open('xb') as f:f.write(out)
    check((H/'Sizes.json').read_bytes()==out)
    print(sha256(out).hexdigest())
