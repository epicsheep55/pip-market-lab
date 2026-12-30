"""Post-score numerical audit of the proof, with a one-microdollar allowance at every sale.
No alternative calendar, gain target or parameter search. Standalone Python 3.12 -I -S -B.
"""
import csv
import datetime as dt
from fractions import Fraction as Q
import hashlib
import json
import math
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent
SRC = "3b74d88b0d67615dfc7a2415560cd6d6933fd9f56232826565925684fcd54b7a"
MICRO = 1_000_000


def sha(name):
    return hashlib.sha256((ROOT/name).read_bytes()).hexdigest()


def save(name, data):
    raw = (json.dumps(data,sort_keys=True,indent=2)+"\n").encode("ascii")
    target = ROOT/name
    if not target.exists():
        with target.open("xb") as handle:
            handle.write(raw)
    assert target.read_bytes()==raw
    print(name,sha(name))


def audit():
    assert sys.version_info[:2]==(3,12) and sys.dont_write_bytecode and __debug__
    assert sha("Receipt.json")==SRC
    receipt = json.loads((ROOT/"Receipt.json").read_bytes())
    for name in ("Decisions.csv","Months.csv"):
        assert sha(name)==receipt["outputs"][name]
    pins = dict(code=sha("guard.py"),original_receipt=SRC)
    if sys.argv[1]=="seal":
        save("GuardSeal.json",dict(frozen=pins,utc=dt.datetime.now(dt.UTC).isoformat()))
        return
    assert sys.argv[1]=="check" and sha("GuardSeal.json")==sys.argv[2]
    assert json.loads((ROOT/"GuardSeal.json").read_bytes())["frozen"]==pins
    assert sys.float_info.radix==2 and sys.float_info.mant_dig==53 and sys.float_info.rounds==1
    # Each binary multiplication contributes less than 1/32768 microdollar below 2**37.
    # A multiplier approximation error of 1e-15 contributes at most 4e-5 microdollar.
    pmax = 10_000*MICRO
    per_mul = Q(1,32768)
    error = 4*(pmax*Q(1,10**15)+per_mul)+per_mul
    assert 4*(pmax+per_mul)<2**37 and error<1
    rows = list(csv.DictReader((ROOT/"Decisions.csv").read_text("ascii").splitlines()))
    months = list(csv.DictReader((ROOT/"Months.csv").read_text("ascii").splitlines()))
    answers = []
    for family,total in (("Adaptive",331),("Monthly",112)):
        for share,s in (("7.75%",Q(31,400)),("10%",Q(1,10))):
            for cost,q,c,observed in (("free",Q(1),0,1.),("standard",Q(998,1000)**2,6200,.998**2)):
                assert abs(Q(observed)-q)<=Q(1,10**15) and observed<=1
                def include(r):
                    return r["calendar"]==family and r["cost"]==cost and r["share"]==share
                events = [r for r in rows if include(r) and r["mode"]=="continuous" and r["policy"]=="all"]
                ideal = [r for r in months if include(r) and r["mode"]=="continuous" and r["policy"]=="oracle"]
                assert len(events)==total and len(ideal)==16
                U = 40000*MICRO
                g = {}
                for r in events:
                    R = Q(float.fromhex(r["ratio_hex"]))
                    assert 0<R<4 and U*s<=pmax
                    # Any principal in [0, s*B] has profit no larger than this increasing envelope.
                    gain = max(0,math.ceil(U*s*max(0,q*R-1)-c+1))
                    U += gain
                    key = r["sale"][:7]
                    g[key] = g.get(key,0)+gain
                assert U<100_000*MICRO
                cap = 40000*MICRO
                months_ge_4000 = []
                for m in ideal:
                    change = g.get(m["month"],0)
                    cap += change
                    assert Q(m["net"])*MICRO<=change
                    assert 0<=cap-Q(m["closing"])*MICRO<10_000
                    if change>=4000*MICRO:
                        months_ge_4000.append(m["month"])
                    if m["month"]=="2026-07":
                        year = cap
                assert cap==U and year<88000*MICRO and U-year<16000*MICRO and U<104000*MICRO
                answers.append(dict(calendar=family,share=share,cost=cost,year_cap_micro=year,
                    full_cap_micro=U,next4_cap_micro=U-year,months_possibly_reaching_4000=months_ge_4000,
                    first_month_gain_cap_micro=g["2025-08"]))
    save("Rounding.json",dict(original=SRC,guard=sha("GuardSeal.json"),per_sale_error_lt_micro=str(error),
                             added_per_sale_micro=1,rounding="round positive upper gain upward to a microdollar",
                             results=answers))


if __name__=="__main__":
    audit()

