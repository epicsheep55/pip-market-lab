"""Time and cash challenge on an invented, reproducible 521-day hourly path. No CSV access."""
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parent))
from replica import *
import random
def series():
    tape={}
    rng=random.Random(217)
    for n in NAMES:
        tape[n]={}
        close=D(100)
        for t in range(ORIGIN,STOP,HOUR):
            jump=rng.choice((-15,-10,-5,0,5,10,15))
            op=max(D(10),close+D(jump)/100)
            close=max(D(10),op+D(rng.randrange(-30,32))/100)
            low=min(op,close)*(D('.78') if rng.random()<.001 else D('.997'))
            high=max(op,close)*D('1.005')
            # Deliberately switch 5% of fake hours below either active cap.
            vol=D(200 if rng.random()<.05 else 1000000)
            tape[n][t]=Bar(op,high,low,close,vol,vol*op)
    return tape

def test():
    data=series()
    rules=venue()
    cache={}
    result={}
    for k in [1,3]:
        for mode in ['retain','pay']:
            trial_result=trial(data,rules,k,10,mode,cache=cache)
            rows=trial_result['sales']
            months=trial_result['months']
            assert len(months)==17 and months[-1][4]==0 and len(rows)>100
            assert trial_result['frozen'] is None and trial_result['counts']['most_held']==k
            assert trial_result['counts']['scan']==2056
            assert any(z[-1] for z in rows)
            assert sum(r[4] for r in months)>=0
            assert all(r[4]==0 or r[1]>=40000 for r in months)
            for i,month in enumerate(months):
                seen=[z for z in rows if stamp(z[3])[:7] <= month[0]]
                opened=[z for z in rows if stamp(z[2])[:7] <= month[0]]
                paid=sum(z[4] for z in months[:i+1])
                assert month[1]+paid==40000+sum(z[10] for z in seen)
                assert month[2]+paid==40000+sum(z[9] for z in seen)-sum(z[8] for z in opened)
            result[f'{k}/{mode}']=dict(rows=len(rows),months=len(months),payments=sum(m[4]>0 for m in months),stops=sum(m[6] for m in months),counts=trial_result['counts'])
            if mode=='retain':
                omissions=omit(data,rules,k,10,rows,months)
                assert len(omissions)==4 and all(v[1] is not None for v in omissions.values())
                assert len(benchmark(data,rules,k,10))==3
    print('Synthetic only',save('LongExample.json',dict(example=digest(Path(__file__)),freeze=digest(HOME/'Frozen.json'),scope='Invented 521-day calendar. Tests only. No market observations.',results=result)))
if __name__=='__main__':
    test()
