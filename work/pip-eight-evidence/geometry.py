"""Illustrate the existing opening inequality at fixed assumptions. No quotes are changed."""
from decimal import Decimal as D,ROUND_FLOOR
import native as n
from native import ok
def values(program,accounts,fee,price='61.29'):
    ok(program in ('spl','ext') and accounts in ('two','token','bridge','existing')and fee in (50000,21000,5000),'unknown case')
    R=754475 if program=='spl'else 767350
    deposits={'two':R+754475,'token':R,'bridge':754475,'existing':0}[accounts]
    sol=D(price);cap=D('.80');u=sol/D(10**9);scale=D(10**6)
    ok(sol>0 and cap>=D('.42')+D(5050000)*u,'outside opening model')
    def low(a):return int((a*scale).to_integral_value(rounding=ROUND_FLOOR))
    max_micro=low(cap-(R+754475+50000)*u)
    limit=(D('.85')*(deposits+fee)+50000)*u/D('.12')
    min_micro=max(420000,low(limit)+1)
    def room(v):
        p=v/scale
        return p*D('.97')-50000*u-D('.85')*(p+(deposits+fee)*u)
    ok(room(min_micro)>0 and (min_micro==420000 or room(min_micro-1)<=0),'strict lower bound')
    ok(max_micro/scale+D(R+754475+50000)*u<=cap<(max_micro+1)/scale+D(R+754475+50000)*u,'upper bound')
    slots=[]
    for raw in (420000,600000,800000):
        v=min(raw,max_micro)
        slots.append(dict(requested=raw,principal=v,margin=float(room(v)),can_fit=bool(420000<=v and room(v)>0)))
    return dict(minimum=min_micro,maximum=max_micro,gap=max(0,min_micro-max_micro),deposit=float(deposits*u),
        fee=float(fee*u),reserved=float((R+754475+50000)*u),exit=float(50000*u),slots=slots)
def build():
    return {i:{j:{str(k):values(i,j,k)for k in (50000,21000,5000)}for j in ('two','token','bridge','existing')}for i in ('spl','ext')}

