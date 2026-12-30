"""Exercise the retained pure policy with synthetic references and missing windows."""
import sys, hashlib, json
from collections import Counter
from itertools import combinations,product
from pathlib import Path
HERE=Path(__file__).resolve().parent
sys.path[:0]=[str(HERE),str(HERE.parent)]
from clock import put
import inherited as inherited

p=inherited.p
seal=json.loads((HERE.parents[1]/'creative_pools/Seal.json').read_bytes())
assert hashlib.sha256(Path(p.__file__).read_bytes()).hexdigest()==seal['manifest']['files']['policy.py']
count=Counter()


def outcomes(live,prices,offset,nominal):
    """Determine the earliest required failure or trigger using sorted candidate clocks."""
    rule,cover=live
    triggers=[]
    for j in range(1,14):
        price=prices[j]
        if isinstance(price,str):
            if cover=='strict':
                triggers.append((j,'gap'))
        elif price.spot_num*100<=85*nominal*price.spot_den:
            triggers.append((j,'stop'))
        elif price.proceeds>nominal+price.fee and rule=='separate':
            triggers.append((j,'profit'))
    t,reason=triggers[0] if triggers else (None,'deadline')
    observed=p.follow(nominal,prices,cover,rule)
    if reason=='gap':
        assert observed['status']=='unresolved_check' and observed['missing_at']==t
        assert observed['recovered'] is None and observed['change'] is None
        count['unpriced_checks']+=1
        return
    due=t+2 if t else 15
    missed=sum(isinstance(prices[k],str) for k in range(1,t or 14))
    assert sum(observed['gaps'].values())==missed
    assert observed['due']==due and observed['reason']==reason
    if isinstance(prices[due],str):
        assert observed['status']=='unresolved_sale'
        assert observed['recovered'] is None and observed['change'] is None
        count['unpriced_committed_or_scheduled']+=1
    else:
        assert observed['status']=='sold'
        assert observed['change']==prices[due].proceeds-prices[due].fee-nominal
        count['priced']+=1
        if t:
            delay=prices[due].second-prices[t].second
            assert delay==offset and 61<=delay<=179
            count['bound_sales']+=1
        if reason=='profit' and observed['change']<0:
            count['profit_that_became_a_loss']+=1


def test_timing():
    nominal=625000
    fee=5000
    dropped=[()]+[(i,) for i in range(1,16)]+list(combinations(range(1,16),2))
    for j,action,delay in product(range(1,14),('stop','gain','neither'),(61,179)):
        a,b=(59,0) if delay==61 else (0,59)
        base=[None]+[p.Exit(k*60+b,700000,1,nominal+fee,fee) for k in range(1,16)]
        # If a trigger disappears, no later window in this fixture can trigger.
        spot=nominal*85+(action!='stop')
        gain=(action=='gain')
        base[j]=p.Exit(j*60+a,spot,100,nominal+fee+gain,fee)
        base[j+2]=p.Exit((j+2)*60+b,700000,1,nominal+fee-1,fee)
        for missing in dropped:
            checks=base.copy()
            for n,where in enumerate(missing):
                checks[where]=('absent','blocked')[n]
            for live in product(('clock','separate'),('strict','observed')):
                outcomes(live,checks,delay,nominal)


class Synthetic:
    class Snapshot:
        # Artificial ratios, chosen strictly above both stop levels.
        x=1
        y=8_000_000
    @staticmethod
    def entry(*_):
        return 'priced',1
    @staticmethod
    def liquidation(*_):
        return 'priced',710000
    @staticmethod
    def passive(*_):
        return 0
    @staticmethod
    def locked(profile,modern,mark):
        one=lambda size:((size+128)*2575*mark+10**9-1)//10**9
        return (one(170) if profile!='reuse' else 0)+(one(165) if profile=='target_bridge' else 0)


def test_missing_slots():
    for original in product(('absent','blocked','priced'),repeat=3):
        for order in [(3,2,1),(1,1,1)]:
            picks=[]
            for rank,kind in enumerate(original,1):
                records=[(order[rank-1]+60*k,Synthetic.Snapshot()) for k in range(16)]
                if kind!='priced':
                    records[0]=(order[rank-1],kind)
                picks.append(dict(rank=rank,modern=True,records=records))
            result=inherited.settle(picks,[100000000]*16,Synthetic,'new',75)
            active=[i for i,k in enumerate(original) if k=='priced']
            expected=min(active,key=lambda i:(order[i],i),default=None)
            for path in result['cases']:
                for branch in ('clock','separate'):
                    out=path[branch]
                    assert out['ledger']['entries']==out['ledger']['closed']==len(active)
                    assert out['ledger']['terminal'] is not None
                    assert out['ledger']['complete']==(len(active)==3)
                    assert [i for i,row in enumerate(out['rows']) if row.get('bridge',0)]==(
                        [expected] if expected is not None else [])
                    assert all(row.get('paid') is None for i,row in enumerate(out['rows']) if i not in active)
                    count['purchase_and_bridge']+=1


def test_ranks():
    # A candidate lacking the fifth minute cannot be selected. The next candidate
    # with a repeated target cannot consume another position.
    def spans(n):
        return [set(range(j*100,j*100+n)) for j in range(5)]
    rows={i:spans(n) for i,n in enumerate([10,8,7,6,5])}
    rows[0][-1]=set()
    selected,available=inherited.leaders(rows,{0:0,1:1,2:1,3:2,4:3})
    assert selected==[1,3,4] and available==4
    count['predecessor_and_duplicate_target']+=1


if __name__=='__main__':
    test_timing()
    test_missing_slots()
    test_ranks()
    assert sum(count[k] for k in ['unpriced_checks','unpriced_committed_or_scheduled','priced'])==37752
    put('Boundaries.json',dict(count))
    print('Synthetic boundaries, declined entries and missing sale cases verified.')
