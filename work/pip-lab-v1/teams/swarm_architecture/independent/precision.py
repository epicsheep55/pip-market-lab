"""Sub-unit precision probes. No revised screen import."""
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parent))
from reserve_checked import *
def precision():
    bid=10**26
    ask=bid+10**23
    old=(bid,ask,P*4,P*4,VOL*4)
    win=(bid,ask-1,P,P,VOL)
    same=(bid,ask,P,P,VOL)
    assert float(Fraction(ask-bid,ask+bid))==float(Fraction(ask-1-bid,ask-1+bid))
    assert Fraction(ask-bid,ask+bid)>Fraction(ask-1-bid,ask-1+bid)
    c=set_case('precision',n=2,slots=1,remember=False)
    a,b=c.rows
    loser=a[:3]+old
    winner=b[:3]+win
    yield replace(c,tag='tiny stronger spread',rows=(loser,winner)),('p0001',),'single'
    yield replace(c,tag='exact spread uses deeper quote',rows=(loser,b[:3]+same)),('p0000',),'single'
    yield replace(c,tag='same asset across aliases',rows=(loser,winner),
                         catalog={**c.catalog,('V0','p0001'):c.catalog['V0','p0000']}),('p0001',),'single'
    d=set_case('reservation',n=4)
    first,second,x,y=d.rows
    best=(bid,bid+1,P,P,VOL)
    nextbest=(bid,bid+2,P,P,VOL)
    yield replace(d,tag='one-unit under incumbent',rows=(first[:3]+best,second[:3]+nextbest,x[:3]+old,y[:3]+win)),('p0000','p0003'),'replaced'
    yield replace(d,tag='rational tie across units',rows=(first[:3]+best,second[:3]+nextbest,x[:3]+old,
              y[:3]+(bid*2,ask*2,P,P,VOL))),('p0000','p0002'),'replaced'
    for offset in (0,1,2,3,7,10**17):
        u=bid+offset
        a=u+u//1000
        q=((u+1,a+1),(u,a))
        assert Fraction(q[0][1],q[0][0])<Fraction(q[1][1],q[1][0])
        yield replace(c,tag=f'two prices move {offset}',rows=(loser[:3]+q[1]+old[2:],winner[:3]+q[0]+win[2:])),('p0001',),'single'
    for d1 in (1,2,10**10):
        a=10**26
        e=10**23
        yield replace(c,tag=f'reversed quantity advantage {d1}',rows=(loser[:3]+(a,a+e,P,P,VOL),
                     winner[:3]+(a,a+e+d1,P*4,P*4,VOL*4))),('p0000',),'single'
def expected():
    rec={}
    for c,pairs,stage in precision():
        values,status=ref(c)
        assert status==stage and tuple(x['pair']for x in values['shortlist'])==pairs
        rec[c.tag]=stamp(binary((values,status)))
    return rec
if __name__=='__main__':
    assert __debug__ and sys.dont_write_bytecode and sys.flags.isolated and sys.flags.no_site and sys.version_info[:2]==(3,12)
    memo=pins('ReserveSeal.json','Reserve-01.json','reserve_run.py','precision.py','../Shared.md')
    assert memo['Reserve-01.json']=='f541589ab3b6e3ec78e52f5e385e765d584eb582fb4f82ef88660745a5224da8'
    e=expected()
    print('Precise ties',save(here/'ExtraSeal.json',dict(sources=memo,expected=e)),len(e))
