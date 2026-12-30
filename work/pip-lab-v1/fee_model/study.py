"""Static sensitivity study. Read isolated source text only. No application imports."""
from pathlib import Path
from hashlib import sha256
from decimal import Decimal, ROUND_DOWN, ROUND_CEILING
import ast
import json
import sys

HERE=Path(__file__).resolve().parent
LAB=HERE.parent
CODE=LAB/'entry_clock'/'boundary3'/'scratch'
CALCULATOR=LAB.parent.parent/'outputs'/'Pip-Day'/'Costs.html'
EXPECTED={
 'live/preflight.py':'378198276463217f85c3da4c6c73571315c527b7a03f27ab701c2058c1c66fe7',
 'live/admission.py':'c6e65e06425a792cb4315f7a3ccafe2fad88067b3f2ded445ea864de45ec59ea',
 'live/exchange.py':'a5c5816dcd0466f17b1d33ab13029d0101cb17cc0e48a3f11392259ad1dfde11',
 'live/session.py':'04a6460617d5530a12dcc7ee2c3ca9eb9528f19998dcc12725d205957d320ac6',
 'live/routes.py':'28ee43737ecb5b31823e6d7daa2fafa2117fb74f66d6fccf414feb7ba9837047',
 'agents/trade.py':'c15791f391a7998c796821523f381e0201c3b1361f05963ed600a21131c3298e',
}
DESIGN='49432f4254a8af8b1abf54c3ee3ff81dd21e7b7302753cdd63d5a3f7dd5344a9'
UI='4d21745b20ab040c1071fa92323b1aab9e81ed86096a09e5114104c0d2cedfb9'
D=Decimal
LAMPORT=D('.06')  # USDC millionths at $60
TARGET=(128+170)*2575
BRIDGE=(128+165)*2575
BOTH=TARGET+BRIDGE
HAIRCUTS=[0,10,25,40,100]

def digest(f):
    return sha256(f.read_bytes()).hexdigest()

def money2(x):
    n=x*2
    assert n==int(n)
    return int(n)

def floor(x):
    return int(x.to_integral_value(rounding=ROUND_DOWN))

def inputs():
    assert __debug__ and digest(HERE/'Plan.md')==DESIGN and digest(CALCULATOR)==UI
    for key,h in EXPECTED.items():
        assert digest(CODE/key)==h,key
    body=(CODE/'live/preflight.py').read_text(encoding='utf8')
    assignments={node.targets[0].id:node.value.value for node in ast.parse(body).body
        if isinstance(node,ast.Assign) and len(node.targets)==1 and isinstance(node.targets[0],ast.Name)
        and isinstance(node.value,ast.Constant)}
    cap,limit,price,high=(assignments[k] for k in ('FEE_CAP','CU_LIMIT','CU_PRICE','RENT_CAP'))
    assert all(type(x) is int and x>0 for x in (cap,limit,price,high))
    assert 'set_compute_unit_limit(CU_LIMIT), set_compute_unit_price(CU_PRICE)' in body
    assert 'num_required_signatures == 1' in body and 'cost = _u(cost, 1, FEE_CAP)' in body
    assert 'getFeeForMessage' in body and 'Signature.default()' in body
    assert 'sum(amounts[n] for n in sizes)' in (CODE/'live/exchange.py').read_text(encoding='utf8')
    assert 'FEE_CAP + rent' in (CODE/'live/admission.py').read_text(encoding='utf8')
    priority=int((D(limit)*price/1000000).to_integral_value(rounding=ROUND_CEILING))
    fee=5000+priority
    assert (fee,priority,cap,high)==(21000,16000,50000,5000000)
    return dict(limit=limit,price=price,base=5000,priority=priority,fee=fee,maximum=cap,initial_deposit=high)

def size(plan,values):
    first=floor(820000-LAMPORT*(values['maximum']+values['initial_deposit']))
    assert first>=420000 and BOTH<=values['initial_deposit']
    if plan<=first:
        return plan
    return min(plan,floor(820000-LAMPORT*(values['maximum']+BOTH)))

def case(p,rent,entry,sale,cap):
    m=D(p)
    setup=rent*LAMPORT
    outlay=m+entry*LAMPORT+setup
    ok=(p>=420000 and outlay<=820000 and D('.97')*m-cap*LAMPORT>outlay*D('.85')
        and m-(entry+cap)*LAMPORT>=m*D('.95'))
    record=dict(p=p,setup2=money2(setup),blocked=not ok,minbp=None,lastbp=None,net2=None)
    if not ok:
        return record
    spent=outlay+LAMPORT*sale
    def net(move,h):
        gross=floor(m*(10000+move)*(10000-h)/100000000)
        return money2(gross-spent)
    needed=floor(spent)+1
    minimum=int(((D(needed)-m)*10000/m).to_integral_value(rounding=ROUND_CEILING))
    last=10000-int((D(needed)*100000000/(10070*m)).to_integral_value(rounding=ROUND_CEILING))
    assert 0<minimum<=2500 and net(minimum-1,0)<=0<net(minimum,0)
    if last<0:
        assert net(70,0)<=0
    else:
        assert last<=10000 and net(70,last)>0>=net(70,last+1)
    record.update(minbp=minimum,lastbp=None if last<0 else last,net2=[net(70,h) for h in HAIRCUTS])
    return record

def result():
    v=inputs()
    fee,cap=v['fee'],v['maximum']
    rows={}
    for proposed in [420000,620000,820000]:
        p=size(proposed,v)
        for name,rent in [('none',0),('target',TARGET),('bridge',BRIDGE),('both',BOTH)]:
            for entry,sale in [(cap,cap),(fee,cap),(fee,fee)]:
                rows[f'{proposed}_{name}_{entry}_{sale}']=case(p,rent,entry,sale,cap)
    assert len(rows)==36
    return {'plan':DESIGN,'source':EXPECTED,'page':UI,'implementation':digest(Path(__file__)),'parameters':v,
            'haircuts':HAIRCUTS,'sizes':{'destination':TARGET,'bridge':BRIDGE,'combined':BOTH},'rows':rows}

def save(p,r,make):
    raw=(json.dumps(r,sort_keys=True,indent=2)+'\n').encode('ascii')
    if make and not p.exists():
        with p.open('xb')as g:
            g.write(raw)
    assert p.read_bytes()==raw
    return digest(p)

if __name__=='__main__':
    action,*params=sys.argv[1:]
    assert action in ('record','verify') and len(params)==1 and digest(Path(__file__))==params[0]
    r=result()
    print(save(HERE/'Cases.json',r,action=='record'),r['parameters'])
    for n in ('50000_50000','21000_50000','21000_21000'):
        group=[v for k,v in r['rows'].items() if k.endswith('_'+n) and not v['blocked']]
        print(n,len(group),[sum(v['net2'][i]>0 for v in group) for i in range(len(HAIRCUTS))],r['rows']['820000_none_'+n])
