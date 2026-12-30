"""Bookkeeping bridge on earlier published results. No new strategy."""
from pathlib import Path
from decimal import Decimal as D
from datetime import datetime,UTC
import csv, sys, json,hashlib
HERE=Path(__file__).resolve().parent
T=HERE.parent/'teams'
inputs={}
def where(team,source,**cols):
    p=T/team/(source+'.csv')
    inputs[team+'/'+p.name]=hashlib.sha256(p.read_bytes()).hexdigest()
    with p.open(encoding='utf8',newline='')as f:
        return [r for r in csv.DictReader(f) if all(r[k]==v for k,v in cols.items())]
def cross():
    key=dict(window='continuous',costs='standard',rule='baseline')
    [a]=where('net_hold','Accounts',**key)
    x=where('net_hold','Sales',**key)
    [b]=where('quantity_hold','Accounts',window='prior',kind='lot',adverse_bp='10')
    y=where('quantity_hold','Sales',case='prior/10/lot')
    z=where('quantity_hold','Sales',case='all/10/lot')
    assert (len(x),len(y),len(z))==(332,252,266)
    assert [dict(r,case=None)for r in y]==[dict(r,case=None)for r in z[:len(y)]]
    def signature(r):
        return r['symbol'].removesuffix('USDT'),datetime.fromisoformat(r['entry_utc']).replace(tzinfo=UTC)
    def net(r):return D(r.get('net_usd',r.get('net')))
    def best(xx):return max(xx,key=net)
    def sumf(xx,k):return sum(D(r[k])for r in xx)
    keys=[set(map(signature,xx)) for xx in (x,y)]
    assert list(map(len,keys))==[len(x),len(y)]
    assert signature(best(x))==signature(best(y))==('ZEC',datetime(2025,10,1,13,tzinfo=UTC))
    old,g1,f1=D(a['end_usd']),D(a['gross_usd']),D(a['proportional_usd'])+D(a['fixed_usd'])
    new,g2,f2=D(b['cash']),D(b['gross']),D(b['fees'])+D(b['adverse_and_ticks'])
    assert g2==sumf(y,'gross') and f2==sumf(y,'fees')+sumf(y,'adverse_and_ticks')
    assert f1==D('0.0062')*len(x)+D(a['proportional_usd'])
    assert old==8+sum(map(net,x))==8+sumf(x,'credit_usd')-sumf(x,'debit_usd')==8+g1-f1
    assert new==8+sum(map(net,y))==8+sumf(y,'credit')-sumf(y,'debit')==8+g2-f2
    assert g2-g1+(f1-f2)==new-old
    return dict(inputs=inputs,identical_prefix=len(y),same_name_and_entry=len(keys[0]&keys[1]),
        Oct1_ZEC_net=[str(net(best(z)))for z in (x,y)],
        dollars=[dict(study=study,sales=n,price_gain=str(g),expenses=str(f),end=str(v))for study,n,g,f,v in
                 [('net_hold',len(x),g1,f1,old),('quantity_hold',len(y),g2,f2,new)]],
        gross_change=str(g2-g1),expense_saving=str(f1-f2),net_change=str(new-old),
        subsequent_days_1_to_27_December_net=str(sum(map(net,z[len(y):]))),
        dec27_result=str(8+sum(map(net,z))))
if __name__=='__main__':
    assert __debug__ and sys.version_info[:2]==(3,12) and sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode
    p=HERE/'Bridge.json'
    b=(json.dumps(cross(),indent=2,sort_keys=True)+'\n').encode()
    if sys.argv[1:]==['--write']:
        with p.open('xb') as f:f.write(b)
    assert p.read_bytes()==b
    print(b.decode())
