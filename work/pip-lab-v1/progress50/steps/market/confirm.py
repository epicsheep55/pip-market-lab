"""Reconcile both scheduled public indications. No network, market or wallet access."""
from pathlib import Path
from datetime import datetime,timezone
from decimal import Decimal as D
import sys,hashlib,json,runpy
F=Path(__file__).resolve().parent
R=F.parents[1]/'execution/round33'
def read(p):
    assert p==p.resolve() and p.is_file()
    return p.read_bytes()
def h(p):return hashlib.sha256(read(p)).hexdigest()
def data(p):return json.loads(read(p))
def count(b):return sum(map(int,b))
def summarize():
    assert h(F/'observe_pair.py')=='38a79423b5d5fe40b5b64935df92ce151b47f19f9d5705aa0aeea025237f5068'
    assert h(R/'verify.py')=='43fcb6e53c585a2e26fc1793c57c0e08f6b588e919542c2299ee67baf8fbce04'
    second=runpy.run_path(str(R/'verify.py'))['receipts'](2)
    assert all(type(r['no_bridge_and_new_bridge'])is tuple and len(r['no_bridge_and_new_bridge'])==2 for r in second['reviews'] if r.get('selected')is not None)
    assert json.dumps(second,sort_keys=True,allow_nan=False)==json.dumps(data(R/'Result.json'),sort_keys=True,allow_nan=False)
    assert len(second['reviews'])==2
    sizes=F.parent/'size/Conditional.json'
    assert h(sizes)==data(F.parent/'size/Agreement.json')['primary']
    frozen=[x for x in data(sizes)['rows']if x['capital_cents']==800]
    logs=[];last=None
    for i,v in enumerate(second['reviews'],1):
        assert v['visit']==i
        a,b=F/f'Visit-{i}.json',F/f'Start-{i}.json'
        if not a.exists():
            assert v.get('missing')and not v['complete']
            logs.append(dict(visit=i,missing=True,start_present=b.exists()))
            continue
        q=data(a)
        assert h(b)==q['attempt'] and h(a)==v['input_sha256'] and q['plan']==h(F/'Plan.md')
        started=datetime.fromtimestamp(q['started_ms']/1000,timezone.utc)
        assert started.strftime('%Y%m%d%H%M')=='2026122923'+('14'if i==1 else '19')
        assert q['program']==h(F/'observe_pair.py') and q['scope']=='public_only'
        assert not q['live_authority']and q['verified_trades']==0
        if not v['checkable']:
            assert q['stopped'] and not q['disarmed']
            logs.append(dict(visit=i,stopped=True,reason=q['reason']))
            continue
        rows=q['rows']
        assert q['coverage'] and q['disarmed'] and q['reason']==v['reason'] and v['rows']==len(rows)
        picks=[]
        for j,r in enumerate(rows):
            assert r['i']==j and (last==r['market'])is r['duplicate']
            ok=bool(0<=r['age_ms']<=60000 and 0<=r['migration_ms']<=60000 and r['rug'] and r['verified']
                   and r['migration']and r['recent']and r['size']in (165,170) and r['base']in ('SOL','USDC')and not r['duplicate'])
            assert r['eligible'] is ok
            if ok:picks.append(j)
        idx=picks[0] if picks else None
        assert idx==q['selected']==v['selected']and v['eligible']==len(picks)
        out=dict(visit=i,start=started.isoformat(),rows=len(rows),distinct=len({r['market']for r in rows}),
                 diagnostic=len(picks),veto=count(r['veto'] for r in rows),risk_both=count(r['rug']and r['macro']and not r['veto']for r in rows),
                 index_zero_based=idx,skipped_sale=q['sale']is None,complete=v['complete'],reason=q['reason'],source=h(a))
        if idx is not None:
            r=rows[idx]
            last=r['market']
            variants=sorted([m for m in frozen if (m['size'],m['tier_bps'])==(r['size'],r['tier_bps'])],key=lambda m:m['bridge'])
            assert [m['bridge']for m in variants]==[0,1]
            assert {m['principal']for m in variants}=={q['principal']}=={v['principal']}
            assert all(v[k]==r[k]for k in ['tier_bps','size','macro','veto'])
            out.update(principal=q['principal'],tier=r['tier_bps'],size=r['size'],quote_asset=r['base'],
                       macro=r['macro'],rug=r['rug'],any_veto=r['veto'],setup_room=[m['possible']for m in variants])
            for side,expected in (('buy',q['principal']),('sale',(q['buy']or{}).get('minimum'))):
                leg=q[side]
                if leg is None:
                    assert not v['complete']
                    continue
                assert leg['input']==expected and leg['reason']==v[side+'_reason']
                if side=='sale':
                    assert q['buy']['ok']and q['buy']['end_ms']+2600<=leg['start_ms']
                if leg.get('impact')is not None:
                    n=D(leg['impact'])
                    assert (n.copy_abs()>1)==('over_limit'in leg['issues'])
                out[side]=dict(input=leg['input'],impact_points=leg.get('impact'),issues=leg.get('issues',[]),
                               reason=leg['reason'],valid=leg['ok'],elapsed=leg['end_ms']-leg['start_ms'])
            if v['complete']:
                back=q['sale']['minimum']
                assert back==v['sale_minimum']and q['elapsed_ms']<=12000 and q['buy']['ok']and q['sale']['ok']
                out.update(recovery=[back>=m['recover']for m in variants],
                           opening=[m['possible'] and back>=m['required']for m in variants])
        logs.append(out)
    n=sum(bool(r.get('complete'))for r in logs)
    assert n==second['completed_pairs'] and not any(second[k] for k in ('earned_votes','live_authority','progress_change','verified_trades'))
    return dict(controls=h(F/'Plan.md'),benchmark=h(sizes),checker=h(R/'verify.py'),independent=h(R/'Result.json'),
                program=h(F/'observe_pair.py'),measurements=logs,pairs=n,verified_trades=0,earned_votes=0,live_authority=False)
if __name__=='__main__':
    assert sys.flags.isolated and sys.flags.no_site and sys.flags.dont_write_bytecode and __debug__ and sys.version_info[:2]==(3,12)
    assert sys.argv[1:]in (['save'],['verify'])
    a=summarize()
    b=(json.dumps(a,sort_keys=True,indent=2)+'\n').encode()
    p=F/'Agreement.json'
    if sys.argv[1]=='save':
        with p.open('xb')as f:f.write(b)
    assert read(p)==b
    print('visits',len(a['measurements']),'pairs',a['pairs'],'verified trades',a['verified_trades'],h(p))
