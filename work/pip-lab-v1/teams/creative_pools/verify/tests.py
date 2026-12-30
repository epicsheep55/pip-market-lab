"""Small invented cases for timing, reserve and price-quality boundaries."""
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parent))
import independent as a


def synthetic(cash):
    return a.View(10**12,cash*10**7,cash*10**7,(0,0,0,0))


def path(inputs, policy='separate', coverage='strict'):
    values = [inputs.get(j,synthetic(620_000)) for j in range(16)]
    return a.decide(values,[100*10**6]*16,10**6,75,625_000,coverage,policy)


def check():
    assert a.trigger(85,200,100,'separate')=='stop'
    assert a.trigger(86,100,100,'separate') is None
    assert a.trigger(86,101,100,'separate')=='gain'
    assert a.trigger(86,101,100,'clock') is None
    first = path({1:synthetic(800_000), 2:'absent', 3:synthetic(500_000)})
    assert first['deadline']==3 and first['trigger']=='gain' and first['after']<0 and not first['gaps']
    assert path({1:'absent'})['outcome']=='missing_check'
    assert path({1:'absent'},coverage='observed')['outcome']=='sold'
    assert path({1:synthetic(450_000),3:'absent'},coverage='observed')['outcome']=='missing_sale'
    assert path({14:'absent'})['deadline']==15
    assert path({13:synthetic(450_000)})['deadline']==15
    assert path({1:synthetic(450_000),2:synthetic(800_000)},'clock')['trigger']=='stop'
    assert a.sell(synthetic(620_000)._replace(real=1),10**6,100*10**6,75)=='reserve'
    assert a.network(100*10**6+1)==5001
    x = dict(tx=1,prior=(3,4),post=(4,3),tag='none',rates=(0,0,0,0),physical=1)
    assert a.view(x,x)=='same_transaction'
    assert a.view(x,dict(x,tx=2))=='reserve_change'
    assert a.view(x,dict(x,tx=2,prior=(4,3),rates=(1,0,0,0)))=='rate_change'
    assert a.view(x,dict(x,tx=2,tag='formula'))=='event_exception'
    tape = {i:[synthetic(620_000)]*16 for i in (1,2,3)}
    tape[1][0] = 'absent'
    group = a.replay(tape,{1:False,2:False,3:False},{1:1,2:4,3:2},[100*10**6]*16,
                     'new',75,'strict','clock')
    assert group['purchases']==2 and group['slots'][2]['locked']==2*group['slots'][1]['locked']
    print('Synthetic checks passed')


if __name__=='__main__':
    check()
