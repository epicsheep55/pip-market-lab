"""Boundary checks for the first-ticket economic trigger. No historical inputs."""
from itertools import permutations
from fractions import Fraction as F
from cost_grid import merge,price,require,Hour,BLOCK,SCALE
from cost_math import verify_funding,MODELS,BASE,UNIT,P,A,B,crosses,evaluate,trigger,grid
from cost_scores import controls

def tests():
    verify_funding()
    n=0
    def ok(value,why):
        nonlocal n
        require(value,why)
        n+=1
    ok(BASE.entry==81999915425 and BASE.debit==82306365425,'economics')
    ok(BASE.limit==700063,'integer boundary')
    ok(crosses(B,A) and crosses(B,A-1) and not crosses(B,A+1),'exact threshold')
    ok(price(b'0.00000001')==10**10 and price(b'1')==SCALE,'price')
    ok(merge([]) is None and merge([(0,8,7,6,7)])is None,'bad hour')
    ok(merge([(5,7,9,6,9),(50,11,13,5,10)])==Hour(7,5,10,5,50,50),'open low and close')
    for m in MODELS:
        x=P*m.num
        nonstop=(m.limit+1)*m.den
        ok(m.proceeds(x,nonstop)==m.limit+1 and m.proceeds(x,nonstop-1)==m.limit,'strict floor')
        regular=Hour(x,x,x,0,0,0)
        bad=Hour(x,nonstop-1,x,0,0,0)
        path=[regular]*BLOCK
        path[2]=Hour(x,nonstop,x,0,0,0)
        ok(evaluate(path,0,m).at==719,'exact stop edge')
        path[2]=bad
        ok(evaluate(path,0,m).at==2 and evaluate(path,0,m).kind=='low','entry hour')
        path[2]=regular
        path[718]=Hour(nonstop-1,nonstop-2*m.den,x,0,0,0)
        g=evaluate(path,0,m)
        ok(g.at==718 and g.kind=='gap' and g.net<g.at_open,'gap')
        path[719]=path[718]
        path[718]=regular
        y=evaluate(path,0,m)
        ok(y.kind=='terminal_gap' and y.net==g.at_open,'last open')
        path[719]=bad
        ok(evaluate(path,0,m).net==m.proceeds(x,x)*UNIT-m.debit,'ignore final low')
    bar=lambda p:Hour(p,p,p,0,0,0)
    blank=[bar(10000)]*BLOCK
    ok(trigger(blank)is None,'idle')
    for d in range(1,30):
        trial=blank[:]
        trial[24*d]=bar(8757)
        trial[24*d+1]=bar(1)
        trial[24*d+2]=bar(8800)
        ok(trigger(trial)==d,'all days')
        ok(evaluate(trial,d,BASE).q==819057,'no peek into lag hour')
    trial[24]=bar(8757)
    ok(trigger(trial)==1,'first only')
    card=grid(blank)
    ok(card['day'] is None and len(card['gains']['primary'])==30,'grid')
    for count in range(1,8):
        days=[None,1,2,2,None,3,1][:count]
        def row(i,d):
            vals=[(i+1)*(k+1)-i*i for k in range(4)]
            return dict(symbol='X',block=i,day=d,gains={'primary':vals})
        group=[row(i,d) for i,d in enumerate(days)]
        outcomes=controls(group,'primary')
        for key in ('permuted','active_permuted'):
            ids=[i for i,d in enumerate(days) if key=='permuted' or d is not None]
            tot=0
            ways=0
            for pp in permutations(ids):
                ways+=1
                tot+=sum(group[i]['gains']['primary'][days[j]] for i,j in zip(ids,pp) if days[j] is not None)
            ok(F(tot,ways)==outcomes[key],'exact assignment mean')
    return n

if __name__=='__main__':
    print(tests(),'synthetic checks')
