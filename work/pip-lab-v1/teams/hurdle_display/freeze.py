"""PIP-111. Generate marked-price test vectors using only the PIP-110 specification."""
import argparse
from fractions import Fraction
from hashlib import sha256
import json
from math import floor
from pathlib import Path
import sys

HERE=Path(__file__).resolve().parent
PLAN=HERE.parents[1]/"chart_cost/Plan.md"
PIN="426bb44bf111bc9a5f37359fc314088c5775de496e0baedea9cc990608930f0b"
PLANS=(420000,620000,820000)
SIZES={"none":(),"target":(170,),"tracker":(170,90),"bridge":(170,165),"both":(170,165,90)}
BP=range(-1500,2501)
# Half-microdollars per lamport at $60/SOL. One fee per leg.
RATE=Fraction(2*60*10**6,10**9)
FEE2=int(50000*RATE)


def setup2(sizes):
    charge=sum(128+size for size in sizes)*2575*RATE
    assert charge.denominator==1
    return int(charge)


def choices(setup):
    # Exhaust the defined microdollar grid, retaining the last passing ticket
    # seen at each proposal. Every amount here is twice the microdollar value.
    best=None
    result={}
    for p in range(420000,820001):
        principal=2*p
        debit=principal+FEE2+setup
        if (debit<=2*820000 and
                97*principal>85*debit+100*FEE2 and
                100*principal>=95*principal+200*FEE2):
            best=p
        if p in PLANS:
            result[p]=best
    return result


def series(p,setup):
    """Tuples of bp, gross microdollars, twice price change and twice net."""
    for bp in BP:
        # Floor the converted balance, including for a negative price change.
        gross=floor(Fraction(p*(10000+bp),10000))
        change=2*(gross-p)
        yield bp,gross,change,change-setup-2*FEE2


def vectors(p,setup):
    if p is None:
        return None,(f"{bp}|blocked\n" for bp in BP),None
    points=list(series(p,setup))
    first=next(bp for bp,_,_,net in points if net>0)
    bp,gross,change,net=points[70-BP.start]
    assert bp==70 and net<0
    lines=(f"{i}|{p}|{delta}|{setup}|{out}|{first}\n" for i,_,delta,out in points)
    return first,lines,dict(gross=gross,change2=change,net2=net)


def generate():
    assert PLAN.resolve()==PLAN and not PLAN.is_symlink() and sha256(PLAN.read_bytes()).hexdigest()==PIN
    cases={}
    for name,sizes in SIZES.items():
        setup=setup2(sizes)
        for planned,p in choices(setup).items():
            first,lines,sample=vectors(p,setup)
            payload="".join(lines).encode("ascii")
            assert payload.count(b"\n")==4001
            cases[f"{planned}_{name}"]=dict(blocked=p is None,p=p,setup2=setup,minbp=first,
                                             sample70=sample,hash=sha256(payload).hexdigest())
    return dict(plan_sha256=PIN,model="marks",from_bp=BP.start,to_bp=BP.stop-1,lines_per_case=len(BP),
                fees2=2*FEE2,cases=cases)


def export(data,key):
    case=data["cases"][key]
    p,setup=case["p"],case["setup2"]
    if p is None:
        print("bp,status")
        for bp in BP:
            print(bp,"blocked",sep=",")
        return
    print("bp,p,gross,change2,setup2,fees2,net2,minbp")
    for i,gross,change,net in series(p,setup):
        print(i,p,gross,change,setup,data["fees2"],net,case["minbp"],sep=",")


def main():
    parser=argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    group=parser.add_mutually_exclusive_group()
    group.add_argument("--save",action="store_true")
    group.add_argument("--show",metavar="CASE")
    group.add_argument("--lines",metavar="CASE")
    args=parser.parse_args()
    doc=generate()
    key=args.show or args.lines
    if key:
        if key not in doc["cases"]:
            parser.error("unknown case")
        if args.show:
            return export(doc,key)
        case=doc["cases"][key]
        _,lines,_=vectors(case["p"],case["setup2"])
        sys.stdout.buffer.write("".join(lines).encode("ascii"))
        return
    raw=(json.dumps(doc,separators=(",",":"),sort_keys=True)+"\n").encode("ascii")
    file=HERE/"Expected.json"
    assert file.resolve()==file and not file.is_symlink()
    if args.save and not file.exists():
        with file.open("xb") as stream:
            stream.write(raw)
    if file.exists():
        assert file.read_bytes()==raw,"conflicting fixture"
    print("Expected.json",sha256(raw).hexdigest(),"cases",len(doc["cases"]),"bytes",len(raw))


if __name__=="__main__":
    if not (__debug__ and sys.version_info[:2]==(3,12) and sys.flags.isolated and
            sys.flags.no_site and sys.dont_write_bytecode):
        raise SystemExit("Use Python 3.12 -I -B -S")
    main()

