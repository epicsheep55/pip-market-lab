"""Hold cash movements fixed and diagnose which costs could explain each outcome."""
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from prepare_v2 import *
def analyze(p,fee,seq,case,omit):
    gross=fees=net=commission=adverse=D(0)
    n=0
    charge=D(fee)/10**6
    for r in seq:
        if r['symbol']==omit:continue
        n+=1
        qty,buy,sell,dr,cr,gain,change=(D(r[k])for k in ('units','buy','sell','debit','credit','net','gross'))
        assert dr==qty*buy*D('1.001')+charge
        assert cr==qty*sell*D('.999')-charge
        assert gain==cr-dr
        gross+=change
        net+=gain
        commission+=qty*(buy+sell)*D('.001')
        fees+=2*charge
        gap=change-qty*(sell-buy)
        assert gap>=0
        adverse+=gap
    total=commission+fees+adverse
    assert gross-net==total>0 and n>0
    cut=-net/total if net<0 else D(0)
    return dict(period=p,micro=fee,case=case,omit=omit,n=n,net=net,gross=gross,commission=commission,fixed=fees,
         adverse=adverse,expenses=total,cash=8+net,refund_charges=8+net+commission+fees,refund_all=8+gross,
         required_fraction=cut)
def check(save):
    assert hashed(DIR/'Followups.json')=='2b0e94a825df13cbf691090a536116f4587d6eec0dc29532e5cc6ce27999c396'
    assert hashed(DIR/'Limited.json')==data(DIR/'Followups.json')['pins']['support/Limited.json']
    assert hashed(DIR/'Agreement.json')=='07fc271a7cb69cca139d0708e3142a7118cb29b339383243c449adc6fd9f48d5'
    assert hashed(DIR/'Receipt.json')==data(DIR/'Agreement.json')['ledger']
    output=[]
    for file,reg,field,choice in (('Receipt','', 'strategy','plurality'),('Limited','Limited-', 'omitted','ZEC')):
        for fn,h in data(DIR/(file+'.json'))['files'].items():assert hashed(DIR/fn)==h
        accounts={(r['period'],int(r['micro'])):r for r in rows(DIR/(reg+'Accounts.csv')) if r[field]==choice}
        grouped=defaultdict(list)
        for r in rows(DIR/(reg+'Sales.csv')):
            if r[field]==choice and r['micro'] in ('0','200'):
                grouped[r['period'],int(r['micro'])].append(r)
        assert len(grouped)==(4 if reg else 6)
        for (p,fee),seq in grouped.items():
            base=accounts[p,fee]
            assert int(base['sales'])==len(seq) and int(base['missing'])==int(base['unresolved'])==0
            by=Counter()
            current=D(8)
            for t in seq:
                by[t['symbol']]+=D(t['net'])
                current+=D(t['net'])
                assert current==D(t['settled'])
            full=analyze(p,fee,seq,'blocked_zec'if reg else 'all','')
            assert full['cash']==D(base['cash'])==current
            assert full['net']==D(base['total_net']) and full['gross']==D(base['gross'])
            assert full['expenses']==D(base['cost'])
            output.append(full)
            if not reg:
                name,best=by.most_common(1)[0]
                assert best>0 and sum(x==best for x in by.values())==1
                other=analyze(p,fee,seq,'drop_top',name)
                assert other['cash']==D(base['no_asset'])==current-best
                output.append(other)
            else:assert 'ZEC' not in by
    assert len(output)==16
    for r in output:
        print(*list(r.values())[:5],*[round(r[z],6)for z in ('cash','refund_charges','refund_all','required_fraction')])
    record=dict(files={n:hashed(DIR/n)for n in ('CostQuestion.md','credits.py','Receipt.json','Limited.json','Followups.json')},
         results=keep(DIR/'Credits.csv',table(output),save))
    print(keep(DIR/'Credits.json',pack(record),save))
if __name__=='__main__':
    mode,=sys.argv[1:]
    assert mode in ('save','verify')
    check(mode=='save')
