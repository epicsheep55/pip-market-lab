"""PIP-295 synthetic verification only. No addresses, quotes or live connections."""
from pathlib import Path
from copy import deepcopy
import sys,json
F=Path(__file__).resolve().parent
L=F.parent
T=L/'teams'
sys.path.insert(0,str(F))
import summary as s
def offline(event,args):
    if event.startswith(("socket.", "subprocess.", "os.system")):
        raise RuntimeError("offline")
sys.addaudithook(offline)
sys.path.insert(0,str(L/'router_clock'))
import ledger as quote
sys.path.insert(0,str(T/'broad_catalog'))
import model,outcome
sys.path.insert(0,str(T/'catalog_carry'))
import accounts
sys.path.insert(0,str(T/'broad_ceiling'))
import calc

def scenarios():
    return json.loads((T/'new_route_review'/'Synthetic-inputs.json').read_bytes())

def routes(name):
    return quote.evaluate(scenarios()[name],True)[0]

def catalog(name):
    # Six invented names, one outside the core.
    h=dict(slots=list(s.SLOTS),visits=[],halted=None,schedule='synthetic',head='synthetic')
    for t,slot in enumerate(s.SLOTS):
        if name=='empty' or name=='absent' and t==3:
            h['visits'].append(None)
            continue
        rows=[]
        for j,i in enumerate((1,2,3,4,5,101)):
            if name=='lost' and t==2 and i==1:
                continue
            rows.append(dict(id=str(i),symbol=f"Z{i}",slug=f"toy-{i}",rank=i,active=True,
                price=str(100+t*((j%3)-1)),h="0" if (name=='idle' or (j+t)%6==4) else "1",
                d="1",w="1",cap="200000000",volume=str(10000000+i),page=i//100))
        h['visits'].append(dict(rows=rows,slot=slot,status="complete",screen=model.screen(rows),begin=0,finish=35670+t*10,
            pages=[dict(sync=0),dict(sync=5670)],attempted=2,halted=None))
    z=outcome.analyze(h,len(h['slots']))
    b=accounts.study(h)
    c={'evidence':calc.evaluate(h,z)}
    return z,b,c

def fixtures(name):
    trade,market={'partial':('missed','lost'),'whole':('mixed','complete'),'none':('no_pairs','empty'),
                  'split':('peer','absent'),'idle':('funding','idle')}[name]
    z,b,c=catalog(market)
    return dict(toy=True,source=name,route=s.routes(routes(trade)),catalog=s.broad(z),carry=s.carry(b),ceiling=s.ceiling(c))
