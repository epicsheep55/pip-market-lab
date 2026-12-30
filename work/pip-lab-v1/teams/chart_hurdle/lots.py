"""Supplementary test for the two-decimal counterexample only."""
import json
import sys
from fractions import Fraction as Q
from hashlib import sha256
from pathlib import Path

here = Path(__file__).resolve().parent
if not (__debug__ and sys.version_info[:2] == (3, 12) and sys.flags.isolated
        and sys.flags.no_site and sys.dont_write_bytecode):
    raise SystemExit("Requires standalone Python 3.12 -I -S -B")

scope = sha256((here/"Lots.md").read_bytes()).hexdigest()
assert scope == "5fc90d01b97543c65631078b5c6df29e04f5ce3153bd55a6cf2915b694df3ac1"
fee = 3000
setup = 46041
cap = 820000 - setup - fee
atom = 10_000
eligible = 0
intervals = []
best = None
for p in range(420000, cap+1):
    assert 97*p > 85*(p+setup+fee)+100*fee and 5*p >= 200*fee
    eligible += 1
    qty = 103*p//(100*atom)
    gross = qty*atom*1007*103//100000
    net = gross-p-setup-2*fee
    outcome = dict(principal=p, atoms=qty, gross=gross, net=net)
    if best is None or net > best["net"]:
        best = outcome
    if net > 0:
        if intervals and p == intervals[-1][1]+1:
            intervals[-1][1] = p
        else:
            intervals.append([p, p])
last = outcome
# Derive independent ranges by intersecting each atom's price interval
# with the last principal whose total cost is below the sale proceeds.
alt = []
for n in range(1, last["atoms"]+1):
    lo = max(420000, -(-n*atom*100//103))
    sale = int(n*atom*Q("1.007")*Q("1.03"))
    hi = min(cap, -(-(n+1)*atom*100//103)-1, sale-setup-2*fee-1)
    if lo <= hi:
        alt.append([lo,hi])
assert alt == intervals
result = dict(scope=scope, checked=eligible, best=best, upper=last, positive_intervals=intervals,
              positive_count=sum(b-a+1 for a,b in intervals),
              counterexample=best["net"]>0>=last["net"])
data = (json.dumps(result,indent=2,sort_keys=True)+"\n").encode("ascii")
output = here/"Lots.json"
if not output.exists():
    with output.open("xb") as f:
        f.write(data)
assert output.read_bytes()==data
print(data.decode(),sha256(data).hexdigest())
