"""Preserve the failed PIP-170 stress example and audit the originally chosen prices."""
from datetime import UTC, datetime
from fractions import Fraction
from math import ceil
from pathlib import Path
import json
import runpy
import sys
import traceback

here = Path(__file__).resolve().parent
original = runpy.run_path(str(here/"check.py"))
digest, save = original["digest"], original["save"]
original["check_seal"](False)
inputs = ["Seal.json","examples.py","Correction.md","Ledger.json","../Sales.csv","../Receipt.json"]
hashes = {name:digest(here/name) for name in inputs}
command, = sys.argv[1:]
assert command in ("seal","run")
if command == "seal" and not (here/"ExamplesSeal.json").exists():
    save("ExamplesSeal.json",dict(sha256=hashes,utc=datetime.now(UTC).isoformat()))
assert json.loads((here/"ExamplesSeal.json").read_bytes())["sha256"] == hashes
if command=="seal":
    raise SystemExit
for name, expected in json.loads((here.parent/"Receipt.json").read_bytes())["sha256"].items():
    assert digest(here.parent/name)==expected
try:
    original["synthetic"]()
except AssertionError as exc:
    at = traceback.extract_tb(exc.__traceback__)[-1]
    assert at.line=='assert fast["both"]<0<fast["original"] and slow["both"]<0<slow["original"]'
    failure = {"file":Path(at.filename).name,"line":at.lineno,"test":at.line,"observed":"AssertionError"}
else:
    raise ValueError("Expected the original counterexample to fail")
ledgers = json.loads((here/"Ledger.json").read_bytes())
cap = {}
for w in original["WINDOWS"]:
    count = ledgers["paths"][f"original/{w}/standard"]["n"]
    cap[w] = {"original":count,"ceiling_with_less_trading":count-1,
              "feasible_with_100_nonforced":count>100}
ratios = {"flat":(110,110), "early_rise":(110,100), "first_sale":(103,100),
          "late_sale":(94,100), "stop_gap":(80,100), "stop_touch":(85,100)}
results = {}
for cost,(bp,fee) in original["COST"].items():
    hurdle = Fraction((620000+2*fee+1)*10000**2,620000*(10000-bp)**2)-1
    first_bp = ceil(10000*hurdle)
    raw = lambda ratio:original["raw_net"](ratio,cost)
    assert raw(1+first_bp/10000)>0>=raw(1+(first_bp-1)/10000)
    model = {k:raw(a/b) for k,(a,b) in ratios.items()}
    exact = {k:(620000*a*(10000-bp)**2)//(b*10000**2)-620000-2*fee
             for k,(a,b) in ratios.items()}
    assert all(abs(exact[k]-v)<=1 for k,v in model.items())
    assert model["early_rise"]>0>model["flat"] and model["late_sale"]<model["first_sale"]
    assert (model["first_sale"]>0 if cost=="standard" else model["first_sale"]<0)
    assert model["stop_gap"]<model["stop_touch"]<0
    assert 10*model["flat"] < 2*model["flat"] < 0
    results[cost] = dict(raw_net=model,exact_net=exact,minimum_profitable_move_pct=float(hurdle*100),
                         first_profitable_whole_bp=first_bp,
                         flat_loss_at_two=2*model["flat"],flat_loss_at_ten=10*model["flat"])
save("Counterexamples.json",dict(failed_test=failure,sealed_by=digest(here/"ExamplesSeal.json"),
    cases=results,original_ceiling=cap,units="net microdollars",ratios=ratios,
    streak_checks="original test reached cost assertion after buy hours 13, 49 and exit hour 21"))
print("Original assertion reproduced. Fixed artificial prices evaluated.")
