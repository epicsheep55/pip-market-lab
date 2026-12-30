"""Hand-set boundary checks. No price or ledger files read."""
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parent))
import method as m
from fractions import Fraction


class Toy:
    def __init__(self,horizon,anchors,gap=None):
        self.d=3600*1200
        self.h=horizon
        self.left=self.d-(7*horizon+1)*3600
        self.anchors=anchors
        self.gap=gap
        self.seen=[]

    def opening(self,name,t):
        assert name=='sample' and self.left<=t<self.d
        self.seen.append(t)
        i=(t-self.left)//3600
        if i==self.gap:
            return None
        return self.anchors[i//self.h]

    def trial(self,p=620000):
        return m.screen(self,'sample',self.d,p,self.h)


def test():
    m.environment()
    assert not m.threshold(Fraction(626200*1000**2,620000*998**2)-1)
    first=Fraction(626201*1000**2,620000*998**2)-1
    assert m.threshold(first) and not m.threshold(first-Fraction(1,10**15))
    for h in (12,24,48,96):
        falling=Toy(h,[100,98,96,94,92,90,88,86])
        assert falling.trial()=='retained'
        assert falling.seen==list(range(falling.left,falling.d,3600))
        assert Toy(h,[100,100,100,100,100,200,500,1000]).trial()=='below'
        assert Toy(h,[100,100,100,100,102,104,106,108]).trial()=='retained'
        for gap in (0,1,3*h+1,7*h):
            assert Toy(h,[100,98,96,94,92,90,88,86],gap).trial()=='unavailable'
        no_lookup=Toy(h,[])
        assert no_lookup.trial(610000)=='undersized' and not no_lookup.seen
    assert m.affordable(6262000,3100) and not m.affordable(6261999,3100)
    assert m.affordable(6324000,6200) and not m.affordable(6323999,6200)
    cells={'first':[(1,40),(0,100),(0,-10)],'second':[(1,-50)],'third':[(0,-100)]}
    a,b,mixed,yes,no,total=m.random_controls(cells)
    assert (a,b,mixed,yes,no,total)==(Fraction(-20,3),-8,1,1,1,-20)
    assert m.random_controls({})==(0,0,0,0,0,0)
    # A larger change against a losing original can come from avoiding an entire group.
    groups={'win':[(True,5)],'loss':[(False,-100)]}
    assert m.random_controls(groups)==(5,Fraction(-95,2),0,1,1,-95)
    start=m.utc('2026-01')
    def trade(i,net):
        t=start+86400*i
        return [t,'example',t+3600,t+13*3600,'time',620000,None,net,0]
    r=[trade(0,40),trade(1,-50)]
    row=dict(trades=r,net=-10,hold_sol=-12,closed_net=-10)
    base=dict(retained=1,unresolved=False,unresolved_decision=None,unavailable=0,original_sales=2)
    mask=['retained','below']
    out=m.score(row,row,mask,base)
    assert out['net']==40 and out['without_best']==0 and not out['window_pass']
    assert out['random']==[-5,1] and out['timing_delta']==[45,1]
    for i,bad in enumerate((start+1,'another',start,start,'stop',610000)):
        changed=trade(0,40)
        changed[i]=bad
        high=dict(row,trades=[changed,r[1]])
        test=m.score(row,high,mask,base)
        assert test['stress'] is None and test['stress_unmatched']==1
    unknown=m.score(dict(row,net=None),row,mask+['below'],
                    dict(base,unresolved=True,unresolved_decision='below'))
    assert all(unknown[k] is None for k in ('net','without_best','stress','random','usable_net'))
    assert m.retained_account([trade(i,-500000) for i in range(6)],3100)==(None,False)
    return dict(scope='synthetic only',passed=True,checked_horizons=[12,24,48,96],
                trigger=m.fraction(first),falling_sequence_passed=True,group_control=m.fraction(a),
                unmatched_identity_fields=6,open_interval_ends_one_hour_early=True)


if __name__=='__main__':
    print(m.save('Synthetic.json',test()))
