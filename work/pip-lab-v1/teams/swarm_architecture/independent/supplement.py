"""Protocol detail checks predeclared before receiving any production code."""
from vectors import *

MAX=10**27
UTC_MAX=253_402_300_799
CAP=10**9

def extra():
    yield single('zero capacity',False,capacity=0)
    yield single('zero turn',turn=0)
    yield single('maximum turn and cap',turn=CAP,capacity=CAP,providers={'L':(CAP,T,False)})
    yield single('equal book',False,rows=(patch(FRESH,4,999),))
    yield single('classification mismatch',False,rows=(FRESH,patch(FRESH,1,'B')),
                 catalog={**ONE,('L','B'):('sol:alpha','other','USDT',1,True)})
    yield single('classification one malformed',True,rows=(FRESH,patch(patch(FRESH,1,'B'),3,0)),
                 catalog={**ONE,('L','B'):('sol:alpha','other','USDT',1,True)})
    yield single('classification paused',True,rows=(FRESH,patch(FRESH,0,'R')),
                 catalog={**ONE,('R','ABC'):('sol:alpha','other','USDT',1,True)},
                 providers={'L':(1,0,False),'R':(1,0,True)})
    for i in (5,6,7):
        yield single('max valid '+str(i),True,rows=(patch(FRESH,i,MAX),))
        yield single('over max '+str(i),False,rows=(patch(FRESH,i,MAX+1),))
    for i in (3,4,5,6,7):
        yield single('typed float conflict '+str(i),False,rows=(FRESH,patch(FRESH,i,float(FRESH[i]))))
    narrow=('L','ABC',T,1,2,P,P,VOL)
    yield single('unacceptable nominal spread',False,rows=(narrow,))
    yield single('typed bool conflict',False,rows=(FRESH,patch(FRESH,5,True)))
    for value in (0,1,999,1000):
        delta=10**22
        high=999*delta
        ask=1001*delta+value
        yield single('near exact huge spread %d'%value,value==0,rows=(('L','ABC',T,high,ask,P,P,VOL),))
    yield single('malformed venue even if listed',False,rows=(patch(FRESH,1,'AB C'),),catalog={('L','AB C'):ONE['L','ABC']})
    yield single('bad data cannot excuse denied venue',False,rows=(patch(FRESH,2,'today'),),providers={'L':(5,0,True)})
    yield single('same malformed doubles',False,rows=(patch(FRESH,3,None),)*2)
    yield single('crossed old data',True,rows=(FRESH,patch(patch(FRESH,2,T-1),3,999999)))
    yield single('new low turnover',False,rows=(patch(FRESH,2,T-1),patch(FRESH,7,0)))
    yield single('same day wrong clock',False,rows=(patch(FRESH,2,UTC_MAX),))
    yield single('endpoint clock',True,now=UTC_MAX,rows=(patch(FRESH,2,UTC_MAX),))
    yield single('initial clock',True,now=1,rows=(patch(FRESH,2,1),))
    yield single('epoch zero excluded',False,now=1,rows=(patch(FRESH,2,0),))
    a=patch(FRESH,1,'A')
    b=patch(FRESH,1,'B')
    c=patch(patch(FRESH,1,'C'),0,'R')
    d=patch(c,1,'D')
    cat={('L','A'):('sol:a','aa','USD',P,True),('L','B'):('sol:b','aa','USD',P,True),
         ('R','C'):('sol:c','aa','USD',P,True),('R','D'):('sol:d','zz','USD',P,True)}
    yield Case('group skip within round',(a,b,c,d),cat,{'L':(1,0,False),'R':(3,0,False)},capacity=3,
               expect=(('L','A'),('R','D'),('R','C')))
    yield Case('denial shifts turn',(a,b,c,d),cat,{'L':(1,0,True),'R':(3,0,False)},capacity=1,
               expect=(('R','C'),))
    yield Case('asset conflict blocked by cooldown',(a,b,c,d),cat,OPEN,capacity=1,turn=1,
               last={'sol:d':T},expect=(('L','A'),))
    yield Case('classification filters eligible',
               (a,b,c,d),{**cat,('R','D'):('sol:a','zz','USD',P,True)},OPEN,capacity=4,
               expect=(('L','B'),('R','C')))
    yield Case('spread exact price tie',
               (patch(patch(a,3,999*10**21),4,1001*10**21),b),cat,OPEN,capacity=1,expect=(('L','A'),))
    yield Case('spread exact delta',
               (patch(patch(a,3,999*10**21),4,1001*10**21),patch(patch(b,3,999*10**21+1),4,1001*10**21)),cat,OPEN,
               capacity=1,expect=(('L','B'),))
    yield Case('zero weighted by reach',(a,b,c,d),cat,{'L':(0,0,False),'R':(0,0,False)},expect=())
    yield single('ask at maximum',True,rows=(patch(patch(FRESH,3,MAX-1),4,MAX),))
    yield single('ask over maximum',False,rows=(patch(patch(FRESH,3,MAX),4,MAX+1),))
    yield single('other known venue max pause',True,providers={**OPEN,'R':(3,UTC_MAX,False)})
def bad():
    base=single('bad')
    for key,limit,lower in (('ticket',MAX,1),('now',UTC_MAX,1),('capacity',CAP,0),('turn',CAP,0)):
        for v in (None,True,0.0,lower-1,limit+1,'3'):
            yield replace(base,tag=f'invalid {key} {v!r}',**{key:v})
    for field,values in ((0,(-1,True,2.0,CAP+1)),(1,(-1,True,2.0,UTC_MAX+1)),(2,(1,'no',None))):
        for v in values:
            yield replace(base,tag=f'invalid provider {field} {v!r}',providers={**OPEN,'R':patch(OPEN['R'],field,v)})
    for key in ('','bad name','X'*97):
        yield replace(base,tag='invalid last key '+key,last={key:T})
        yield replace(base,tag='invalid provider key '+key,providers={**OPEN,key:(1,0,False)})
    for v in (0,-1,True,UTC_MAX+1,None,20.0):
        yield replace(base,tag='invalid last timestamp '+repr(v),last={'sol:beta':v})
    yield replace(base,tag='too many rows',rows=(FRESH,)*100001)
