"""Derive every displayed assumption using the sealed synthetic pair, offline only."""
from pathlib import Path
from hashlib import sha256
from fractions import Fraction
from decimal import Decimal
from math import ceil
from html.parser import HTMLParser
import os,json,sys,re
HERE=Path(__file__).resolve().parent
FIX=HERE.parents[1]
OUT=HERE.parents[5]/'outputs/Pip-Strategies'
def h(b):return sha256(b).hexdigest()
def need(v):
    if not v:raise ValueError('display mismatch')
def pinned(path,digest):
    b=path.read_bytes()
    need(path.is_file() and not path.is_symlink() and h(b)==digest)
    return b
def cents(r):
    t=Fraction(r)/10000
    d=Decimal(t.numerator)/Decimal(t.denominator)
    x=format(d,'f')
    if '.' in x:x=x.rstrip('0').rstrip('.')
    return x+'¢'
def cell(leg,mode,key):
    base=600000
    back=leg['pair']['sale']['quote']['minimum']
    projection=leg['projections'][key]['model']
    result=projection[mode]
    net=Fraction(result['net_before_setup_micro_usd'])
    fees=6000 if mode=='ceiling' else 40000
    loss=base-back
    need(result['risk_ok']==(net>=570000) and net==back-fees and back<base)
    locked=projection['ceiling']['locked_micro_usd']
    cash=None if locked is None else net-Fraction(locked)
    m=dict(allow=cents(loss),fees=cents(fees),risk=result['risk_ok'])
    if cash is None:
        m.update(what='After fees, before setup',available=cents(net),cash='Unknown',
                 gap='Setup costs unknown',need='Unknown',locked='Unknown',shares=None)
    else:
        held=Fraction(locked)
        gross=ceil(base+fees+held)
        if mode=='ceiling':need(projection[mode]['need_cash']==gross)
        share=[cash,loss,fees,held]
        need(sum(share)==base)
        m.update(what='Cash available from 60¢',available=cents(cash),cash=cents(cash),
                 gap=cents(base-cash)+' short',need=cents(gross),locked=cents(held),
                 shares=[float(100*v/base)for v in share])
    m['verdict']=cents(net)+(' clears' if m['risk']else ' misses')+' the 57¢ check before deposits.'
    if key=='two':
        m['note']='Illustration only. Two deposits would trigger the separate opening stop in the network model.'
    elif key=='unknown':
        m['note']='The plan stays on hold until setup costs and the amount available to trade are known.'
    else:
        m['note']='The check allows up to a 3¢ loss before deposits. The resale must also cover both fees and any held cash to break even.'
    return m
def pages():
    need(OUT.resolve()==OUT and OUT.is_dir())
    data=json.loads(pinned(HERE/'Outcome.json','293dfd2ca8912abfff67e25c0472eeed031f1a01f4df56d0519fd87488c1f40d'))
    pinned(FIX/'evidence50/joined/Verification.json','7da3a08d81db397b6ba9da64ee86a2276d71deeb1dce5c7a690421769ff5815e')
    need(data['authority']is False and not data['market_observations'])
    matrix={k:{v:{z:cell(leg,v,z)for z in ('no_new_deposit','one','two','unknown')}
          for v in ('ceiling','reference')}for k,leg in data['results'].items()}
    need(set(matrix)=={'Order','Build'})
    temp=(HERE/'Lab.template.html').read_text(encoding='utf8')
    need(temp.count('__MATRIX__')==1)
    primary=temp.replace('__MATRIX__',json.dumps(matrix,separators=(',',':'),ensure_ascii=True,sort_keys=True,allow_nan=False))
    out={'Lab.html':primary.encode('utf-8')}
    for name,folder,pin in [('Coverage.html','breadth','c2b7f65f0f0521f17285ad36e5d8e45a5882d15e4f348f16eb36565a96b75865'),
                           ('NativeTest.html','native','ec9a451b366ff2afbc6e3639b8f853f51f7ea6345c6a5d0ec1941c977c58ccc1')]:
        raw=pinned(FIX/'visual'/folder/name,pin)
        need(not re.search(rb'<script',raw,re.I))
        out[name]=raw
    for key,b in out.items():
        need(not re.search(rb'<(?:iframe|form|object|embed|link|img)|https?://|fetch\(|XMLHttpRequest|WebSocket',b,re.I))
        for x in re.findall(rb'href="([^"]*)"',b):
            name=x.decode('ascii')
            need(re.fullmatch(r'[A-Za-z]+\.html',name) and (name in out or (OUT/name).is_file()))
    return out
if __name__=='__main__':
    batch=pages()
    for file,raw in batch.items():
        dest=OUT/file
        need(not dest.is_symlink())
        if dest.exists():need(dest.read_bytes()==raw)
    for file,raw in reversed(list(batch.items())):
        dest=OUT/file
        if sys.argv[1:]==['publish'] and not dest.exists():
            with dest.open('xb')as fp:
                fp.write(raw)
                fp.flush()
                os.fsync(fp.fileno())
        need(dest.read_bytes()==raw)
    print({k:h(v)for k,v in batch.items()})
