import random,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from ledger import Bar,CLOCKS,MARKETS,aggregate,decision,paths,parse,upper,value,check,FEES,START,TIME,F
def sample(count=6):
    p={k:[Bar(100,100,100,100)]*141 for k in MARKETS+['SOL']}
    for k in MARKETS[:count]:p[k][19]=Bar(100,101,100,101)
    return p
def tests():
    assert decision(sample(5),20)==(5,[])
    x=sample()
    assert decision(x,20)==(6,MARKETS[:3])
    x['ADA'][20]=Bar(1,11002,1,2)
    assert decision(x,20)[1]==MARKETS[:3]
    x['ADA'][21]=Bar(100,104,100,104)
    x['ADA'][22]=Bar(111,111,111,111)
    x['ADA'][23]=Bar(103,103,103,103)
    a,b=paths(x,'Separate','standard')
    assert a[0]['signal']==21 and a[0]['exit']==23 and a[0]['reason']=='profit signal'
    assert a[0]['net']==value(100,103,FEES['standard'])[1]
    assert all(z['exit']==24 for z in paths(x,'Joint','standard')[0][:3])
    assert all(z['exit']==40 for z in paths(x,'Fixed','standard')[0][:3])
    x['ADA'][23]=Bar(80,90,78,88)
    y=paths(x,'Separate','standard')[0][0]
    assert y['reason']=='gap'and y['gross']==-124000
    x['ADA'][22]=Bar(101,103,85,100)
    y=paths(x,'Separate','standard')[0][0]
    assert y['reason']=='stop'and y['exit']==22 and y['gross']==-93000
    z=sample();z['ADA'][21]=Bar(100,200,50,125)
    assert upper(z['ADA'],20)==(4,21,21)
    z['ADA'][40]=Bar(110,1000,1,100)
    assert upper(z['ADA'],20)==(4,21,21)
    assert aggregate(sample(0))[0]['cases']['standard']['Separate']['sales']==0
    y=sample();del y['SOL']
    assert aggregate(y)[0]['cases']['standard']['SOL']is None
    del y['ATOM']
    assert not aggregate(y)[0]['primary_available']
    constant=sample(0)
    for k in MARKETS:
        for t in CLOCKS:
            constant[k][t-1]=Bar(100,102,100,102)
            constant[k][t+1]=Bar(100,100,77,80)
    a,b=paths(constant,'Fixed','stress')
    assert not any(d['blocked'] for d in b) and b[-2]['balance']==6340145 and b[-1]['balance']==6008174
    for k in MARKETS:
        for t in CLOCKS:
            constant[k][t+1]=Bar(100,100,100,100)
            constant[k][t+2]=Bar(70,76,66,70)
    a,b=paths(constant,'Fixed','stress')
    assert sum(int(bool(d['blocked']))for d in b)>0 and b[-1]['balance']<6324000
    header='open_ms,open,high,low,close,volume,close_ms,trades'
    rows=[str(TIME+i*60000)+',99,100,98,99,100,'+str(TIME+(i+1)*60000-1)+',2'for i in range(141)]
    enc=lambda r: ('\n'.join([header,*r])+'\n').encode()
    assert len(parse(enc(rows)))==141
    for bad in (rows[:-1],rows+rows[-1:],rows[::-1],rows[:1]*141,[r.replace(',99,100,98,',',99,97,98,')for r in rows],[r[:-1]+'0'for r in rows]):
        try:parse(enc(bad))
        except ValueError:pass
        else:raise ValueError('accepted invalid input')
    rng=random.Random(179)
    for _ in range(6):
        px=sample()
        for k in px:
            for i in range(141):
                a,b=[rng.randrange(85,120)for _ in range(2)]
                px[k][i]=Bar(a,max(a,b)+2,min(a,b)-1,b)
        rec,s,h,u=aggregate(px)
        assert len(h)==54 and len(u)==216
        for t in CLOCKS:
            for m in MARKETS:
                z=px[m]
                proxy,_,_=upper(z,t)
                assert proxy>=max(F(z[t+20].o)/z[i].l for i in range(t+1,t+20))
    print('passed chronology, thresholds, exit precedence, admissions, coverage and six random tables')
if __name__=='__main__':tests()
