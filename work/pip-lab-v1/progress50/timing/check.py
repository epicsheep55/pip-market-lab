"""Match the external summaries, each pair and each scarce-comparison count. No price requests."""
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parent))
from compare import *
CALC=HERE/'evidence/round15/calculator'
HOLD=HERE/'ideas/round15'
PINS={
    CALC/'Summary.csv':'dc15c40718d0ba624ed9a6f92591447027178d6ca4e68c5cc8dbe5f56904a73c',
    CALC/'Pairs.csv':'b3baa40cca6404a21f58e1e1b8bfb880295569d18b740899db2c1318182c6530',
    CALC/'Spot.csv':'c96fb91430f47a079c8aa8941e577d67d7692472959db0c064b526c84af4947a',
    ROOT/'Receipt.json':'3c25338345d786f6203a10e582963e33dfd2b52fbbc6175f8e076d708fa8958f',
    HOLD/'Agreement.json':'5732aecac69e87458e6268246e0257ed8a5a9e2a367b833ef0f343b303f2240a'}
def idx(p,keys):
    col=keys.split()
    items=list(rows(p))
    result={tuple(t[k] for k in col):t for t in items}
    assert len(result)==len(items)>0
    return result
def compare(src,other,keys,places):
    calc=idx(CALC/other,keys)
    own=idx(ROOT/src,keys)
    assert calc.keys()==own.keys()
    error=D(0)
    for k,r in calc.items():
        for field,val in r.items():
            local=own[k][field]
            if field in places and val and local:
                diff=abs(D(val)-D(local))
                assert diff<D('1e-44'),(field,diff)
                error=max(error,diff)
            elif field=='net':assert D(local)==D(val)
            else:assert local==val,(field,local,val)
    return dict(count=len(calc),maximum_error=error,matched_fields=len(next(iter(calc.values()))))
def main(save):
    getcontext().prec=80
    info=digest()
    for file,h in PINS.items():assert hashed(file)==h
    origin=data(ROOT/'Receipt.json')
    assert origin['program']==hashed(ROOT/'compare.py') and origin['prices']==PRICES
    for name,h in origin['results'].items():assert hashed(ROOT/name)==h
    pairs=compare('Differences.csv','Pairs.csv','period micro decision symbol',{'peer_mean','difference'})
    result=compare('Summary.csv','Summary.csv','period micro group',{'mean','median','no_best','no_month'})
    distribution=compare('PeerCounts.csv','PeerCounts.csv','period micro group peers',set())
    assert pairs['count']==info['selected'] and result['count']==18 and distribution['count']==558
    market=idx(ROOT/'Opportunities.csv','venue micro decision symbol')
    spot=idx(CALC/'Spot.csv','venue micro decision symbol')
    assert len(spot)==32
    for k,r in spot.items():
        a=market[k]
        assert a['status']==r['status'] and r['verified']=='1'
        if a['status']=='ok':
            assert a['reason']==r['category'] and D(a['net'])==D(r['checked_net'])
        else:assert a['status']==r['category'] and not r['checked_net']
    holds=data(HOLD/'Agreement.json')
    for file,h in holds['source_files'].items():assert hashed(HOLD/file)==h
    assert hashed(HOLD/'Results.csv')==holds['results'] and hashed(HOLD/'Plan.md')==holds['plan']
    fixed=idx(HOLD/'Results.csv','period micro mode symbol')
    assert len(fixed)==84
    ledger=idx(ROOT/'Summary.csv','period micro group')
    record=[]
    for p,m,g in sorted(ledger):
        if g!='all':continue
        r=ledger[p,m,g]
        cash=8+D(r['net'])
        for mode in ('hold','stop'):
            alt=fixed[p,m,mode,'ZEC']
            assert D(alt['combined'])==cash and alt['status']=='closed'
            assert D(alt['net'])+8==D(alt['cash'])
        record.append(dict(period=p,micro=m,combined=cash,zec_hold=alt['zec_hold'],
                 zec_stop=alt['cash'],sol_hold=alt['sol_hold'],mean=D(r['mean']),
                 no_zec=D(ledger[p,m,'other']['mean']),median=D(r['median'])))
    receipt=dict(source={p.relative_to(HERE).as_posix():h for p,h in PINS.items()},program=hashed(ROOT/'check.py'),
                 counts=distribution,summary=result,pairs=pairs,spot=len(spot),histogram=hashed(CALC/'PeerCounts.csv'),hold=record)
    print(keep(ROOT/'Agreement.json',pack(receipt),save),pairs,result,distribution)
    for r in record:print(r['period'],r['micro'],*(round(D(r[k]),6)for k in ('combined','zec_hold','zec_stop','sol_hold','mean','no_zec')))
if __name__=='__main__':
    cmd,=sys.argv[1:]
    assert cmd in ('save','verify')
    main(cmd=='save')
