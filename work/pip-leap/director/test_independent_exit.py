"""Synthetic boundary checks of the frozen independent engine. No observations or executable orders."""
from fractions import Fraction as F
from exit_independent import simulate, BASE, FEE, RENT

P=723662
LOCK=1521825

def bars(rows):
    return [[300*i,*map(F,row)] for i,row in enumerate(rows)]

def staged(rows,p=P,lock=LOCK,adverse=False):
    assert len(rows)==12
    return simulate(p,lock,bars(rows),'staged',adverse)

def check():
    events=lambda result:[(row[1],row[2],row[3]) for row in result['events']]
    # The earlier price at 120 does not qualify. The high of 240 cannot change the 155 low.
    sample=[(100,108,100,105),(105,131,102,120),(160,166,118,120),
            (120,168,118,160),(160,240,155,200),(200,222,75,90)]+[(90,90,90,90)]*6
    a=staged(sample)
    assert events(a)==[('first',2,560422),('second',1,350264),('hard',1,131349)]
    assert a['net']==F('212842.34575') and a['end']==1800
    assert staged(sample,lock=0)['net']==306115
    assert staged(sample,adverse=True)['net']<a['net']
    # Same opening and closing prices, but a low on the confirming bar.
    first=(100,160,100,160)
    strong=(160,160,160,160)
    b=staged([first,(160,180,75,160)]+[strong]*10)
    assert [e[:2] for e in events(b)]==[('first',2),('hard',2)]
    assert b['events'][0][0]==300 and b['events'][1][0]==600
    # A filled first tier activates the previous confirmed price for a trailing stop.
    c=staged([first,(160,250,144,160)]+[strong]*10)
    assert c['exit']=='trail' and c['end']==600
    assert staged([first,(160,250,'144.00001',160)]+[strong]*10)['end']>600
    # Gross mark sufficiently high, but exact net-half floor too low.
    flat=('141.1',)*4
    assert F('1.411')*P>=F('1.2')*(P+FEE+LOCK*RENT)
    assert 2*(int(F('1.411')*P*BASE/2)-FEE)<F('1.2')*(P+FEE+LOCK*RENT)
    assert int(F('1.411')*P*BASE)-FEE>=F('1.2')*(P+FEE+LOCK*RENT)
    r=staged([(100,'141.1',100,'141.1')]+[flat]*11)
    assert r['rechecks']==11 and not r['first'] and r['exit']=='time'
    # A close signal must survive the next opening. Mark drop to 130 invalidates TP1.
    failed=staged([first]+[(130,130,130,130)]*11)
    assert failed['rechecks']==1 and not failed['first'] and failed['exit']=='time'
    # Same observation, different class on a larger gap. No TP is paid.
    gap=staged([first]+[(80,90,70,80)]*11)
    assert gap['exit']=='hard' and gap['end']==300 and gap['raw']==int(F(4,5)*P*BASE)
    assert not gap['first']
    # Final-bar close is time liquidation even when high enough for a first tier.
    q=staged([(100,100,100,100)]*11+[first])
    assert q['exit']=='time' and len(q['events'])==1 and q['end']==3600
    # Exact hard-stop equality vs a one-millionth mark above.
    threshold=F(85,100)*(P+FEE+LOCK*RENT)/P*100
    assert 96<threshold<97
    for rise,why in [(0,'hard'),(F(1,1000000),'time')]:
        candle=(100,110,threshold+rise,100)
        assert staged([candle]*12)['exit']==why
    # A high alone never authorizes a sale.
    assert not staged([(100,1000,98,100)]*12)['first']
    # Same chart series. 15-minute comparison sees exactly the first three bars.
    x=bars([(100,101,99,100)]*12)
    assert simulate(P,0,x[:3],'legacy')['end']==900
    assert simulate(P,LOCK,x,'mark')['end']==3600
    # Net threshold legacy can fire under an otherwise unchanged mark.
    bare=bars([(100,101,98,100)]*12)
    assert simulate(P,LOCK,bare,'legacy')['exit']=='hard'
    assert simulate(P,LOCK,bare,'mark')['exit']=='time'
    return 'Synthetic sale checks passed'

if __name__=='__main__':
    print(check())
