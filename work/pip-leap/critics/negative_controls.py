"""Independent counterexamples to the visible proposal. Never executes repository sources."""
from pathlib import Path
from decimal import Decimal as D, localcontext
import json, hashlib, math, re
from itertools import permutations

root=Path(__file__).resolve().parents[1]
docs={name:(root/"engineering"/name).read_bytes() for name in ("proposal.py","checks.py")}
signature={n:hashlib.sha256(b).hexdigest() for n,b in docs.items()}
text=docs["proposal.py"].decode()
assert all(s in text for s in ["math.nextafter", "self._conflicts", "seen[s.symbol] = (s.at,)", "row[0] + 300 <= at"])
# Only equivalent, independently written models for valid and invalid synthetic sample sequences.
T=1_800_000_000
A=(T,99)
B=(T,101)
old=(T-1,98)
fresh=(T+1,100)
invalid=(T+1,None)

def sequence(packets):
    disputed=None
    last=None
    decisions=[]
    for at,rows in packets:
        rows=[(t,x) for t,x in rows if at-120<=t<=at and x is not None]
        latest=max((t for t,x in rows),default=None)
        choices={x for t,x in rows if t==latest}
        if len(choices)>1:
            disputed=max(disputed or 0,latest)
        if not choices or disputed and latest<=disputed:
            decisions.append("omitted")
            continue
        value=next(iter(choices))
        if last and latest<last[0]:
            decisions.append("older")
        elif last and latest==last[0] and value!=last[1]:
            last=(latest,None)
            decisions.append("revised")
        else:
            last=(latest,value)
            decisions.append(value)
    return decisions

p=sequence([(T,[A]),(T+30,[B]),(T+60,[A]),(T+70,[old]),(T+90,[fresh])])
assert p==[99,"revised","revised","older",100]
for group in permutations((A,B,old)):
    q=sequence([(T,group),(T+30,[A]),(T+60,[B]),(T+70,[old]),(T+90,[fresh])])
    assert q==["omitted"]*4+[100]
fallback=sequence([(T+1,[A,invalid])])
assert fallback==[99]
# Check fractional quote depth close to *every* integer floor across both sides.
sides=[5000,1500,700,900,1000,600,500,1400,2000]
def downgrade(x):
    f=float(x)
    return math.nextafter(f,-math.inf) if f.is_integer() and D.from_float(f)>x else f
checked=0
unguarded_errors=0
with localcontext() as ctx:
    ctx.prec=100
    for side in sides:
        for threshold in (side,side//5):
            for x in (D(1),D(2),D("0.0001"),D("0.25")):
                for k in (-1,0,1):
                    for digits in (8,12,15,17,20,24,28,32):
                        qty=(D(threshold)/x)+D(k).scaleb(-digits)
                        actual=qty*x
                        assert (downgrade(actual)>=threshold)==(actual>=threshold)
                        unguarded_errors+=int((float(actual)>=threshold)!=(actual>=threshold))
                        checked+=1
    depth=D("99.99")*D("10.001000100010001")
    assert depth<1000 and float(depth)==1000 and downgrade(depth)<1000
turnover="4999999.9999999999"
assert re.fullmatch(r"-?[0-9]{1,32}(?:\.[0-9]{1,32})?",turnover)
assert D(turnover)<5000000 and float(turnover)==5000000
report=dict(source_signatures=signature,mode="Independent synthetic model and static review, no project code executed.",
            cross_packet=p,same_packet_all_six_permutations=q,older_when_newest_invalid=fallback,
            boundary_cases=checked,without_guard_rounding_errors=unguarded_errors,with_guard_rounding_errors=0,
            subthreshold_exact=str(depth),guarded_depth=downgrade(depth),
            raw_turnover=turnover,if_parsed_as_float=float(turnover),turnover_with_guard=downgrade(D(turnover)),
            scope="Quarantine conflicting individually valid rows until strictly newer data. Existing older valid fallback on malformed newest is separate. No incidence inferred.")
print(json.dumps(report,sort_keys=True,indent=2))
