"""Pre-score independent exhaustive checks on short artificial lists."""
from pathlib import Path
from itertools import combinations_with_replacement,combinations
import sys
sys.path.insert(0,str(Path(__file__).resolve().parent))
import ceiling as c


def controls():
    trials=0
    for n in range(8):
        for data in combinations_with_replacement((-4,-1,0,1,5),n):
            maximum=[max(map(sum,combinations(data,size))) for size in range(n+1)]
            capacity=max([0]+[k for k,x in enumerate(maximum) if x>0])
            for need in range(1,n+2):
                z=c.bound(list(data),need)
                assert z['maximum_profitable_count']==capacity
                assert z['minimum_losses_removed']==(n-capacity if capacity else None)
                assert z['minimum_removed_at_100']==(n-capacity if capacity>=need else None)
                if need<=n:
                    top=max(maximum[need:])
                    assert z['best_net']==top and z['best_count']==maximum.index(top,need)
                    assert z['strict_shortfall']==max(0,1-top)
                    assert z['without_best']==top-max(0,max(data))
                else:
                    assert z['best_net'] is None and z['count_shortfall']==need-n
                trials+=1
    return trials


def boundaries():
    assert c.bound([2]*99)['best_net'] is None
    exact=c.bound([99]+[-1]*99)
    assert exact['best_net']==0 and exact['strict_shortfall']==1 and exact['maximum_profitable_count']==99
    gain=c.bound([100]+[-1]*99)
    assert gain['best_net']==1 and gain['without_best']==-99 and gain['remaining_count']==99
    many=c.bound([1]*101+[0]*4+[-1000])
    assert many['best_count']==101 and many['minimum_removed_at_100']==1 and many['maximum_profitable_count']==105
    odd=c.bound([10,-1,-1,-1,-20],2)
    assert odd['minimum_removed_at_100']==1 and odd['best_count']==2 and odd['best_net']==9
    none=c.bound([-1]*101)
    assert none['best_gain']==0 and none['remaining_count']==100 and none['without_best']==-100
    assert none['minimum_losses_removed'] is None
    rows=[[i,'A',620000,'time',i+1,5,3] for i in range(120)]
    for kind in ('canceled','unresolved'):
        book=c.calendar(rows+[[121,'A',620000,kind,122,None,None]])
        assert book['prefix']==120 and book['higher'] is book['standard'] is None
        assert book['status']=='UNRESOLVED' and book['first_gap']==121
    ticket=c.ledger.change
    assert ticket(420000,25/14,'standard')==320803
    assert ticket(620000,32/31,'stress')==1216
    return dict(strict_tie=0,one_unit=1,no_replacement=True,incomplete_suppressed=True)


def main():
    c.archive.environment()
    assert sys.argv[1:] in ([],['--seal'])
    spec=c.design()
    results=dict(exhaustive=controls(),bounds=boundaries())
    assert spec==c.design()
    print(results)
    if sys.argv[1:]:
        digest=c.record('Seal.json',dict(method=spec,controls=results,status='before new hindsight calculation'))
        c.verify(digest)
        print('Seal',digest)


if __name__=='__main__':
    main()
