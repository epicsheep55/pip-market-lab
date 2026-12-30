"""Analytical checks and synthetic fixtures. No historical inputs."""
from run import *
def uniform(p):return Bar(p*PRICE,p*PRICE,p*PRICE)
def build():
    sol={t:uniform(80) for t in range(epoch(START)-1,epoch(START+3))}
    sol[epoch(START)-1]=uniform(170)
    sol[epoch(START+1)-1]=uniform(88)
    sol[epoch(START+2)-1]=uniform(160)
    return sol
def check():
    p=16999000000
    assert [eligible(p,q) for q in (8798999999,8799000000,8799000001)]==[True,True,False]
    assert not eligible(82*PRICE,1)
    z=PANELS['primary']
    assert [planned(6660000*MICRO,RESERVE,v*PRICE,z)[0] for v in (70,80,200)]==[679686,681642,659105]
    assert [recovery(6390000*MICRO,9000000,9950000,v*PRICE,z) for v in (99,100,101)]==[False,False,True]
    assert [breach(7000000,700000,100*PRICE,v*PRICE,z) for v in (80,86,87)]==[True,True,False]
    assert [sale(8000000,120*PRICE,z)-sale(8000000,v*PRICE,z) for v in (70,120,170)]==[399200,0,-399200]
    def trial(sol):return run(sol,('toy',START,START+3),'primary')
    e=epoch(START+1)+1
    x=epoch(START+2)+1
    sol=build()
    row=trial(sol)
    assert row['exit_type']=='recovery' and row['exposure']==672 and row['exit_price']=='80'
    sol[x-1]=Bar(100*PRICE,40*PRICE,100*PRICE)
    assert trial(sol)['exit_type']=='stop'
    sol=build()
    sol[x]=Bar(100*PRICE,40*PRICE,100*PRICE)
    assert trial(sol)['exit_type']=='recovery'
    del sol[x]
    assert trial(sol)['status']=='unknown_exit'
    del sol[x-1]
    assert trial(sol)['status']=='unknown_stop'
    sol=build()
    sol[e]=Bar(80*PRICE,50*PRICE,80*PRICE)
    assert trial(sol)['exposure']==1 and trial(sol)['exit_type']=='stop'
    del sol[e]
    assert trial(sol)['status']=='missing_entry'
    del sol[e-2]
    assert trial(sol)['status']=='unknown_signal'
    sol=build()
    sol[x-2]=uniform(80)
    assert trial(sol)['exit_type']=='forced'
    sol[e-2]=uniform(89)
    assert trial(sol)['entry']==stamp(x)
    sol[epoch(START)-1]=uniform(70)
    assert trial(sol)['status']=='unused'
    print('Trigger, sizing, rounding, sold-at-open, gap, stop, one-shot and terminal cases passed.')
if __name__=='__main__':check()
