"""Self-contained full-calendar synthetic ledger and deliberate mismatch tests."""
from pathlib import Path
import io,gzip,json,runpy
from types import SimpleNamespace
from copy import deepcopy
HERE=Path(__file__).resolve().parent
x=SimpleNamespace(**runpy.run_path(str(HERE/'audit.py')))
t=x.local('test_replay')
r=x.r
A,B,C=r.SYMS
def exercise():
    n=(r.b.STOP-r.b.START)//r.HOUR
    i0=(r.A-r.b.START)//r.HOUR
    u=r.b.UNIT
    grids=t.flat(n)
    for i in range(i0,n-60,24*90):
        grids[A].l[i-1]=95*u
        grids[B].c[i-1]=grids[B].h[i-1]=120*u
        grids[C].l[i-1]=93*u
    t.miss(grids[C],i0+1)
    t.miss(grids[A],i0+48)
    t.miss(grids[B],n-1)
    packet=io.BytesIO()
    summary=x.compute(grids,packet)
    assert {s:summary['calendar'][s]['absent']for s in r.SYMS}=={A:1,B:1,C:1}
    assert not summary['checks']['favorable']
    assert summary['accounts']['continuous/standard/recovery/all']['status']=='unresolved'
    assert summary['passives']['continuous/standard/'+C]['status']=='entry_missing'
    assert summary['passives']['continuous/standard/'+B]['status']=='unresolved'
    for w,(a,b) in r.WINDOWS.items():
        for s in r.SYMS:assert sum(summary['signals'][w][s].values())==(b-a)//21600
    control={'accounts':{},'passives':{},'checks':deepcopy(summary['checks'])}
    for line in gzip.decompress(packet.getvalue()).splitlines():
        section,key,account=json.loads(line)
        assert x.mini(account)==summary[section][key]
        control[section][key]=account
    candidate=deepcopy(control)
    candidate['extra']='x'*70000
    for path in candidate['accounts'].values():
        path['other']=0
        for t0 in path['trades']:t0['additional']=True
    raw=json.dumps(candidate,indent=2,sort_keys=True)
    checked=x.compare(grids,summary,io.StringIO(raw))
    assert checked['accounts']==96 and checked['passives']==36 and checked['unresolved']>0
    assert checked['trades']==checked['priced']+checked['unresolved']
    def test(document):
        return x.matcher.match(io.StringIO(document),summary,lambda s,k:control[s][k])
    def fail(doc):
        try:test(doc)
        except ValueError:return
        raise AssertionError('matcher accepted a discrepancy')
    assert test(json.dumps(control))==checked
    changes=0
    key='continuous/standard/recovery/all'
    trade=['accounts',key,'trades',0]
    for path,value in [
        (['accounts',key,'cash'],8),(['accounts',key,'sold'],False),
        (['accounts',key,'enough_sales'],0),(['accounts',key,'status'],'resolved'),
        (['accounts',key,'funding_gates','tested'],999),
        (['accounts',key,'decisions','frozen'],0),(['checks','sales_floor'],True),
        (trade+['gross'],0),(trade+['duration'],1),(trade+['reason'],'exit_missing'),
        (trade+['entry_price'],1),(trade+['debit'],62000000000),
        (['accounts',key,'trades'],[]),(['passives','continuous/standard/'+C,'net'],0)]:
        z=deepcopy(control)
        obj=z
        for field in path[:-1]:obj=obj[field]
        obj[path[-1]]=value
        fail(json.dumps(z))
        changes+=1
    for name in ('accounts','passives','checks'):
        z=deepcopy(control);del z[name]
        fail(json.dumps(z));changes+=1
    y=deepcopy(control)
    del y['accounts'][key]
    fail(json.dumps(y))
    y['accounts']['unexpected']=control['accounts'][key]
    fail(json.dumps(y))
    fail('{"accounts":{}, "accounts":{}}')
    fail(json.dumps(control)+'x')
    fail(json.dumps(control)[:-4])
    dup=json.dumps(control).replace('"cash":','"cash": 1,"cash":',1)
    fail(dup)
    return dict(synthetic=True,synthetic_accounts=checked['accounts'],synthetic_passives=checked['passives'],
                price_grids=3,calendar_hours=n,multi_chunk_match=True,contract_discrepancies_refused=changes+6)
if __name__=='__main__':print(exercise())
