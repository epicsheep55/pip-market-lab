"""Limit one public quote pair. No transaction, wallet identifier, API key or live dependency."""
from pathlib import Path
import sys,ast,runpy
from urllib.request import build_opener,Request
from urllib.error import HTTPError
from urllib.parse import urlencode
from decimal import Decimal
F=Path(__file__).resolve().parent
sys.path.insert(0,str(F))
from pair import *
WSOL='So11111111111111111111111111111111111111112'
SOURCE=F.parents[3]/'outputs/crypto_consensus/live/routes.py'
def labels():
    mod=ast.parse(SOURCE.read_bytes())
    d,=[ast.literal_eval(z.value)for z in mod.body if isinstance(z,ast.Assign)and getattr(z.targets[0],'id','')=='DEX_PROGRAM']
    assert set(d)==LAB
    return d
def get(one):
    req=Request('https://api.jup.ag/swap/v2/'+one,headers={'User-Agent':'Pip-Quote-Research/1.0','Accept':'application/json'})
    with build_opener(Deny()).open(req,timeout=7)as reply:
        assert reply.status==200
        body=reply.read(175001)
        assert len(body)<=175000
        return json.loads(body)
def order(a,b,q,exclude):
    src=dict(inputMint=a,outputMint=b,amount=q,slippageBps=75,maxSupportedTransactionVersion=1,
       excludeRouters='jupiterz,dflow,okx',excludeDexes=','.join(exclude))
    query='order?'+urlencode(src,safe=',')
    assert 0<len(query)<5500 and 'taker='not in query
    time.sleep(2.6)
    out={'start':stamp()}
    r=get(query)
    out.update(finish=stamp())
    assert (D.fromisoformat(out['finish'])-D.fromisoformat(out['start'])).total_seconds()<10
    out.update(details(r,a,b,q))
    assert type(r.get('router'))is str and r['router'].lower()in ('metis','jupiterz','okx','dflow')
    out['router']=r['router']
    sub=[]
    for h in r['routePlan']:
        step=h['swapInfo']
        by={a:'start',b:'end',WSOL:'bridge'}
        sub.append([by.get(step.get('inputMint'),'other'),by.get(step.get('outputMint'),'other')])
    out['paths']=sub
    out['fits_shape']=bool(0<len(sub)<=6 and all(x in (['start','end'],['start','bridge'],['bridge','end'])for x in sub)
      and any(x[0]=='start'for x in sub)and any(x[1]=='end'for x in sub)
      and any(x[1]=='bridge'for x in sub)==any(x[0]=='bridge'for x in sub))
    pct=r.get('priceImpactPct')
    out['impact_pct_field']=pct if isinstance(pct,str)and re.fullmatch(r'-?[0-9]{1,8}(?:\.[0-9]{1,28})?',pct)else None
    out['screen']=out['fits_shape']and out['allowed_labels']and out['router'].lower()=='metis'
    return out
def main(pin):
    assert __debug__ and sha(F/'Filter.md')==pin
    allowed=labels()
    original,previous=load('back')
    assert not original['allowed_labels']
    data=dict(plan=pin,record=previous,code=sha(Path(__file__).resolve()),source=sha(SOURCE),fees_known=False,permission=False,start=stamp())
    store(F/'filter-requested.json',data)
    try:
        raw=get('program-id-to-label')
        assert type(raw)is dict and len(raw)>4 and all(type(t)is str and 1<=len(t)<=80 and ','not in t and t.isprintable()for t in raw.values())
        allowed={k for k,v in allowed.items()if raw.get(v)==k}
        assert allowed
        excluded=sorted(set(raw.values())-allowed)
        data.update(allowed=sorted(allowed),excluded_count=len(excluded),excluded_sha=hashlib.sha256(json.dumps(excluded).encode()).hexdigest())
        q=data['purchase']=order(USDC,RAY,500000,excluded)
        if q['screen'] and set(q['labels'])<=allowed:
            sale=data['sale']=order(RAY,USDC,q['minimum'],excluded)
            data['same_quantity']=q['minimum']==sale['input_units']
            data['both_screens']=bool(data['same_quantity']and sale['screen']and set(sale['labels'])<=allowed)
    except HTTPError as ex:data.update(error='http',status=ex.code)
    except Exception as ex:data.update(error=type(ex).__name__,line=sys.exc_info()[2].tb_lineno)
    data.update(finish=stamp())
    store(F/'Filtered.json',data)
    print({k:v for k,v in data.items()if k not in ('source','plan','record','excluded_sha','code','purchase','sale')})
    for leg in ('purchase','sale'):
        if leg in data:print(leg,{k:data[leg][k]for k in ('input_units','expected','minimum','labels','router','paths','impact_pct_field','screen','optional')})
if __name__=='__main__':
    op,pin=sys.argv[1:]
    assert op=='research-only'
    main(pin)
