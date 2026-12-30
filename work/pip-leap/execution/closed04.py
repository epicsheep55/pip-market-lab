"""Frozen handoff only. No other observations."""
import json, hashlib
from fractions import Fraction as Q
from pathlib import Path

b=(Path(__file__).resolve().parents[1]/"architecture/handoffs/public-04.json").read_bytes()
assert hashlib.sha256(b).hexdigest()=="ed4709251a6c82f3f7564b22e850b6c03eab1bb1ec2b9ef7145dbfa018a5e725"
p=json.loads(b,parse_float=Q)
rows=[r for r in p["records"] if r["comparison"]=="cash"]
C=Q(p["allocation"])
assert len(rows)==14 and C==Q(".82")
print("# Four closed starts and the two positive price illustrations\n")
print("Every one of the 14 priced USDT cases reports a 5 USDT minimum for a 0.82 ticket. "
      "All 14 fail both size gates. Neither positive price example was eligible. "
      "Prices below are displayed values, with no depth assumption or observed fill.\n")
print("|Asset|Ask|Later bid|Fractional units at 0.82|Gross change USDT|At 0.998|At 0.995|Total haircut at tie (bp)|")
print("|---|---:|---:|---:|---:|---:|---:|---:|")
slots=[[] for _ in range(4)]
positive=[]
for r in rows:
    assert r["minimum"]==5 and r["entry_gate"]==r["resale_gate"]=="too_high"
    a,b=r["ask"],r["later_bid"]
    gross=C*b/a
    base,stress=[gross*f-C for f in [Q(".998"),Q(".995")]]
    for x,k in ((base,"net"),(stress,"stress")):
        assert abs(100*x/C-r[k])<Q("1e-10")
    slots[r["slot"]].append(base/C*100)
    if base>0:
        positive.append(r["asset"])
        print(f'|{r["asset"]}|{float(a)}|{float(b)}|{float(C/a):.9f}|'
              f'{float(gross-C):+.9f}|{float(base):+.9f}|{float(stress):+.9f}|'
              f'{float(10000*(1-a/b)):.5f}|')
assert positive==["TAOUSDT","LTCUSDT"]
means=[sum(x)/len(x) for x in slots]
assert max(means)<0
print(f"\nAll four start means are negative. Their equal-weight average is {float(sum(means)/4):.6f}%. "
      "The baseline applies 0.998 once to later bid divided by entry ask. The 0.995 stress "
      "replaces that multiplier. Spread is already reflected. At par these are nominal "
      "USDT changes of the same numeric size as USD changes.\n")
print("Conditional on full fractional resale at displayed prices, positive modeled P&L "
      "is also the maximum additional fixed charge for a tie. With a smaller matched quantity "
      "and unused cash retained, gains scale toward zero. With no evidence limiting additional "
      "costs or adverse execution there is no verified lower return bound. Even the idealized "
      "gross resale marks of 0.824392 and 0.822339 are far below 5. No account funding change, "
      "token lock or other venue fee was assumed. Reproduce using closed04.py and public-04.json.")
