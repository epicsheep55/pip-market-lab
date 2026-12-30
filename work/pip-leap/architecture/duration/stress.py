"""Independent generated means and contrast checks, offline."""
from test_time import document,stub
from compare_time import *
from random import Random
from collections import defaultdict
def stress(n):
    gen=Random(211473)
    count=matched=0
    for trial in range(n):
        sample=[];votes=defaultdict(list);incomplete=set()
        for i in STARTS:
            available=gen.randrange(0,10)
            for j in range(available):
                count+=1;state=gen.randrange(30)
                prices=tuple(str(gen.randrange(82,120))for _ in LAGS)
                if state==0:
                    r=stub(i,j,state='invalid')
                    incomplete.add(i+1)
                elif state<4:
                    r=stub(i,j,missing=state-1)
                    incomplete.add(i+1)
                else:
                    r=stub(i,j,bids=prices)
                    votes[i+1].append(tuple(map(int,prices)))
                sample.append(r)
        raw=document(*sample)
        gen.shuffle(raw['rows'])
        stat=evaluate(raw)
        ready=sorted(set(votes)-incomplete)
        matched+=len(ready)
        for f in stat['results']:
            m=Q(10000-f['allowance_bps'],10000)
            def verify_set(keys,x):
                require(x['starts']==len(keys),'n')
                if not keys:
                    require(x['change']is None and not x['positive_starts'],'empty')
                    return
                result=[Q(0)]*3;change=0
                for s in keys:
                    divisor=len(keys)*len(votes[s])
                    for price in votes[s]:
                        for j in range(3):result[j]+=(m*price[j]-100)/divisor
                        change+=(price[2]-price[0])*m/divisor
                require(result==[x['early'],x['hour'],x['long']],'windows')
                require(change==x['change'],'paired change')
            verify_set(ready,f['summary'])
            verify_set(set(ready)&{19,31,43},f['disjoint'])
            gain=lambda s:Q(sum(z[2]-z[0] for z in votes[s]),len(votes[s]))
            winner=max(ready,key=gain) if ready else None
            require(f['most_favorable']==winner,'best or tie break')
            verify_set(set(ready)-{winner},f['without'])
            require(sum(f['transitions'].values())==sum(len(votes[j])for j in ready),'transition matrix')
    print('Generated schedules',n,'team rows',31*9*n,'active or broken',count,'complete starts',matched)
if __name__=='__main__':stress(50)
