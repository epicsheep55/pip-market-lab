"""PIP-200 adverse challenge. Pinned static text and synthetic cases only."""
import ast
from hashlib import sha256
import json
from math import isfinite
from pathlib import Path
import sys


if not (__debug__ and sys.version_info[:2]==(3,12) and sys.flags.isolated and
        sys.flags.no_site and sys.dont_write_bytecode):
    raise SystemExit('Use Python 3.12 -I -S -B')

HERE=Path(__file__).resolve().parent
LAB=HERE.parents[2]
PINS={
    'engine/rules.py':'6d8314d1b7bcbfb34fd4658a5fca42102b1a0c07b72c6f2263bf27db5183622e',
    'engine/sim.py':'af0d9e1b74ff1176ac8db60feec80e2b5360134c3eb1351d44a373883af1b450',
    'engine/tape.py':'1b1122d5d4287793dc341b3430086327f4fd38416b212b01c8c8fd7d467934fe',
    'teams/scale_question/Plan.md':'063e0a1390d1dd4242adf146a797ed4c2870ac2f67d6f78c707fcf9c5f40c47a',
    'teams/scale_question/Schema.md':'e15736cf8697df8019159d93460a36d09db066705a7c3b29caa99ed08ebe09b6',
    'teams/later_prices/Plan.md':'888852d84e336076a61a7d627ca5c3a7b4c1e0f5e5155cc258beceb05d2e4d32',
    'teams/later_prices/Schema.md':'9ce6d8945306587667b22dd5536987c9e0338bdc452175b82e7a1641a200a822',
    'teams/later_prices/critic/Adverse.md':'9a2a8cc8771f770fae6daa9287fbd9f48a6eee29477cfcd97f172cef4cc45b04',
    'teams/later_prices/critic/clocks.py':'6dffe2122aaa385fe23a16d3222994fd50ef14acdb258e6b7ec59af4edd66e4c',
    'teams/later_prices/critic/money.py':'b9df5ee7882834ce36daf29755523e90a760b9b6c8cfe38250b0faa22054bbbc',
}
for file,expected in PINS.items():
    assert sha256((LAB/file).read_bytes()).hexdigest()==expected,file

sys.path.insert(0,str(HERE))
import clocks
import money


def static():
    trees=[ast.parse((LAB/'engine'/path).read_text(encoding='utf8'))
           for path in ('rules.py','sim.py','tape.py')]
    fn={node.name:node for tree in trees for node in tree.body if isinstance(node,ast.FunctionDef)}
    const={item.targets[0].id:ast.literal_eval(item.value)
           for tree in trees for item in tree.body if isinstance(item,ast.Assign)
           and isinstance(item.targets[0],ast.Name) and item.targets[0].id in ('HOLD','SYMS')}
    assert const['HOLD'][10]==24 and const['SYMS']==clocks.NAMES
    lower=next(node for node in ast.walk(fn['score']) if isinstance(node,ast.If)
               and ast.unparse(node.test)=='a == 11')
    pairs={ast.unparse(node) for node in ast.walk(lower) if isinstance(node,ast.Compare)}
    assert pairs=={'a == 11','breadth >= 0.6','r24 > 0','r6 > 0',
                   'breadth <= 0.4','z < -1.75','rsi < 0.4'}
    for key,wanted in {
        'pick':{'n < 4','v[2] > 0'},
        'outcome':{'x.col(j, k, 2) <= 0.85 * entry','o <= 0','entry <= 0','p <= 0'},
        'part':{'busy >= i','i + 1 + h >= b'},
        'month':{'0 <= basebuy <= v','0 <= buy <= q','min(v, q, n) > 0','len(r) == 12'},
    }.items():
        actual={ast.unparse(n) for n in ast.walk(fn[key]) if isinstance(n,ast.Compare)}
        assert wanted<=actual,(key,wanted-actual)
    return dict(arm_11=sorted(pairs),held_hours=24,symbol_order_checked=True)


def coverage():
    # In-memory synthetic sequence. Zero taker amounts are valid with active positive volumes.
    start=int(clocks.ZERO.timestamp())*1_000_000
    spacing=3600*1_000_000
    bar=lambda h:(start+h*spacing,100,102,98,101,3,start+(h+1)*spacing-1,300,2,0,0,0)
    def valid(row,h):
        if len(row)!=12:
            return False
        t,o,hi,lo,c,base,end,q,n,tb,tq,_=row
        return (all(isfinite(v) for v in row[:-1]) and t==start+h*spacing and end==t+spacing-1
                and 0<lo<=min(o,c)<=max(o,c)<=hi and min(base,q,n)>0
                and 0<=tb<=base and 0<=tq<=q and .999*lo*base<=q<=1.001*hi*base)
    ranges=(0,744,1464,2208,2928)
    assert [clocks.stamp(i).day for i in ranges]==[1]*5
    assert [clocks.stamp(i).month for i in ranges]==[8,9,10,11,12]
    needed={(name,m) for name in clocks.NAMES for m in money.MONTHS}
    assert len(needed)==28 and len(needed-{(clocks.NAMES[-1],11)})==27
    counter=0
    for _,m in sorted(needed):
        for h in range(ranges[m-8],ranges[m-7]):
            assert valid(bar(h),h)
            counter+=1
    assert counter==20496
    assert all(valid(bar(h),h) for h in range(-744,0))
    faults=[bar(0),bar(2),bar(1)[:-1]]
    for index,value in ((0,bar(1)[0]//1000),(6,bar(1)[6]+1),(2,99),(3,101),
                        (4,float('nan')),(5,0),(7,241),(8,0),(9,4),(10,301),(7,float('inf'))):
        fault=list(bar(1))
        fault[index]=value
        faults.append(fault)
    assert not any(valid(row,1) for row in faults)
    return dict(expected_extension_pairs=len(needed),expected_hours_per_symbol=2928,
                expected_rows=counter,july_check_rows=744*7,needed_july_features=168*7,
                synthetic_invalid_rows_rejected=len(faults),all_required=True)


def gate():
    def verdict(source,prices,funded_n,standard,sol,no_sale,high):
        return (source and prices and funded_n>=100 and
                all(v is not None for v in (standard,sol,no_sale,high))
                and standard>max(0,sol) and no_sale>0 and high>0)
    baseline=[True,True,100,2,1,1,1]
    assert verdict(*baseline)
    bad=((0,False),(1,False),(2,99),(3,0),(3,None),(4,2),(4,None),
         (5,0),(5,None),(6,0),(6,None))
    for i,v in bad:
        case=baseline.copy()
        case[i]=v
        assert not verdict(*case)
    assert not verdict(True,True,100,0,-1,1,1)
    return dict(funded_full_count_minimum=100,failures_rejected=len(bad)+1,
                strongest_month_and_residual_counts='separate diagnostics')


def run():
    result=dict(synthetic_only=True,sources=PINS,program=sha256(Path(__file__).read_bytes()).hexdigest(),
                static=static(),coverage=coverage(),signals=clocks.signal_checks(),events=clocks.event_checks(),
                calendar=clocks.capacity(),money=money.thresholds(),adversarial=money.challenges(),
                mechanical_witness=money.count_witness(),decision=gate())
    payload=(json.dumps(result,indent=2,sort_keys=True,allow_nan=False)+'\n').encode('ascii')
    proof=HERE/'Proof.json'
    if not proof.exists():
        with proof.open('xb') as f:
            f.write(payload)
    assert proof.read_bytes()==payload
    print(sha256(payload).hexdigest())


if __name__=='__main__':
    run()
