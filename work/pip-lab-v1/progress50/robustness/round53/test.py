"""Read-only PIP-407 replay using Python 3.12 -B -I -S."""
import json
from itertools import combinations
from pathlib import Path
import random
import subprocess
import sys
from time import monotonic

if not (__debug__ and sys.version_info[:2]==(3,12) and sys.flags.isolated
        and sys.dont_write_bytecode and sys.flags.no_site):
    raise SystemExit('Use Python 3.12 -B -I -S test.py')
started=monotonic()
root=Path(__file__).resolve().parent
sys.path.insert(0,str(root))
from proof import digest,load,output,retained,solve,vectors


def synthetic():
    # Independent brute force on small signed vectors, including ties and zero thresholds.
    rng=random.Random(407)
    for _ in range(300):
        a={i:tuple(rng.randrange(-4,7) for _ in range(4)) for i in range(rng.randrange(9))}
        g=tuple(rng.randrange(-2,9) for _ in range(4))
        possible=lambda subset:all(sum(a[i][j] for i in subset)>=g[j] for j in range(4))
        best=next((k for k in range(8) if any(map(possible,combinations(a,k)))),None)
        result,_=solve(a,g)
        assert (result is None)==(best is None)
        if result is not None:
            assert possible(result) and len(set(result))==len(result)==best
    rows={'a':[('one',4,0),('one',-5,0),('two',2,0)],'b':[('one',3,0)]}
    assert vectors(rows,'common')=={'one':(-1,3)}
    assert vectors(rows,'union')=={'one':(-1,3),'two':(2,0)}
    try:
        solve({0:(1,)},(1,),cap=1)
    except TimeoutError:
        pass
    else:
        raise AssertionError('Cap misreported as feasibility.')


def verify():
    pins=json.loads((root/'Seal.json').read_bytes())
    for name,expected in pins.items():
        assert digest(root/name)==expected,name
    synthetic()
    data=output()
    assert data==(root/'Result.json').read_bytes()
    results=json.loads(data)['result']
    subprocess.run([sys.executable,'-B','-I','-S','test.py'],cwd=root/'critic',
                   timeout=max(0.1,28-(monotonic()-started)),check=True)
    from critic.module import analyze
    alternative=analyze()
    rows,_=load()
    for mode in ('common','union'):
        a=alternative[mode]
        assert a['lower']==a['upper']==results[mode]['minimum']
        labels=a['dates']
        assert len(labels)==len(set(labels))==a['upper'] and set(labels)<=vectors(rows,mode).keys()
        assert max(retained(rows,labels).values())<=0
    assert monotonic()-started<30
    print('PIP-407 verified: 582 full sales, 300 synthetic comparisons, two independently proven minima.')


if __name__=='__main__':
    verify()

