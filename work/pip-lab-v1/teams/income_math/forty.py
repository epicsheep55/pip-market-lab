"""PIP-197 exact percentage arithmetic for the new income view."""
from fractions import Fraction as Q
from hashlib import sha256
from pathlib import Path
import json
import sys

HERE=Path(__file__).resolve().parent
PLAN=HERE.parents[1]/"income_lab/Forty.md"
SPEC="e0fb9e19cb7116e9ec8c2d6a88f58b3b7cb46949d582a0df35d3dd4ee971edb2"


def cents(x):
    n=int(x*100+Q(1,2))
    return f"{n//100}.{n%100:02d}"


def case(B,j):
    p=int(B)
    r=Q(j)/100
    return dict(B=B,j=j,gain=cents(p*r),paid=cents(p*r*12),reinvested=cents(p*(1+r)**12),
                plus10=cents(p*Q(11,10)**12),plus25=cents(p*Q(5,4)**12),loss=cents(Q(p,10)))


def build():
    assert PLAN.resolve()==PLAN and not PLAN.is_symlink() and sha256(PLAN.read_bytes()).hexdigest()==SPEC
    cases=[case(s,t) for s,t in [("40000","1"),("12000","1"),("8","1"),("400000","1"),
                    ("40000","0.01"),("40000","1.15"),("40000","10"),("1","0.01"),("1","0.50"),
                    ("1000000000","10"),("55555","2.37"),("1262654","0.29")]]
    assert cases[0]["gain"]=="400.00" and cases[0]["paid"]=="4800.00" and cases[0]["reinvested"]=="45073.00"
    return dict(spec=SPEC,cases=cases,varying=dict(start=40000,months=["+12%","-10%"],
                repetitions=6,arithmetic_mean_pct=1,end=cents(40000*(Q(112,100)*Q(90,100))**6)))


if __name__=="__main__":
    if not (__debug__ and sys.version_info[:2]==(3,12) and sys.flags.isolated and sys.flags.no_site
            and sys.dont_write_bytecode and sys.argv[1:] in ([],["--save"])):
        raise SystemExit("Use Python 3.12 -I -B -S forty.py [--save]")
    data=build()
    raw=(json.dumps(data,sort_keys=True,separators=(",",":"))+"\n").encode("ascii")
    p=HERE/"Forty.json"
    assert p.resolve()==p and not p.is_symlink()
    if sys.argv[1:] and not p.exists():
        with p.open("xb") as out:
            out.write(raw)
    if p.exists():
        assert p.read_bytes()==raw
    print("Forty.json",sha256(raw).hexdigest(),data["cases"][0],data["varying"])

