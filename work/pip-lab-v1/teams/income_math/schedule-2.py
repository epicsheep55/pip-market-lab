"""Dollar trajectories for independent browser review. Values rounded only for comparison."""
from decimal import Decimal as D, localcontext, ROUND_HALF_UP
from hashlib import sha256
from pathlib import Path
import json
import sys

HERE=Path(__file__).resolve().parent


def cents(q):
    return format(q.quantize(D(".01"),rounding=ROUND_HALF_UP),"f")


def cases(name,h):
    r=(HERE/name).read_bytes()
    assert sha256(r).hexdigest()==h
    return json.loads(r)["cases"]


def vectors():
    trajectories=[]
    savings=[]
    with localcontext() as ctx:
        ctx.prec=96
        for row in cases("Expected.json","74184e2e079052121fb1e15ed0fce6f1048f574460939f684dc3539a096659bd"):
            paths=[]
            for order in (("1.32","0.92"),("0.92","1.32")):
                value=D(row["capital"])
                states=[cents(value)]
                for ratio in order:
                    for m in range(1,13):
                        # Evaluate the end-of-month annuity directly within the year.
                        q=D(ratio)**(D(1)/12)
                        p=q**m
                        balance=max(D(0),value*p-D(row["M"])*(p-1)/(q-1))
                        states.append(cents(balance))
                    value=balance
                paths.append(states)
            assert paths[0][-1]==row["up_first"]["end"] and paths[1][-1]==row["down_first"]["end"]
            trajectories.append(paths)
        for row in cases("Growth.json","e9754cac0cece61398b6b1f8576b9276563bd09a660bf82a65a39107563fc834"):
            annual_factor=D(1)+D(row["g"])/100
            factor=annual_factor**(D(1)/12)
            balance=D(8)
            annual=[cents(balance)]
            for month in range(1,int(row["Y"])*12+1):
                balance=balance*factor+D(row["C"])
                if month%12==0:
                    # Preserve exact half-cent ties when no monthly additions
                    # occur. Repeated rounded twelfth roots can land just below.
                    if not int(row["C"]):
                        balance=D(8)*annual_factor**(month//12)
                    annual.append(cents(balance))
            assert annual[-1]==row["with_additions"]
            amount=balance*D(row["w"])/100
            savings.append(dict(annual=annual,monthly_draw=cents(amount/12),annual_draw=cents(amount)))
    return dict(trajectories=trajectories,savings=savings)


if __name__=="__main__":
    if not (__debug__ and sys.version_info[:2]==(3,12) and sys.flags.isolated and sys.flags.no_site
            and sys.dont_write_bytecode and sys.argv[1:] in ([],["--save"])):
        raise SystemExit("Use Python 3.12 -I -B -S schedule-2.py [--save]")
    v=vectors()
    raw=(json.dumps(v,sort_keys=True,separators=(",",":"))+"\n").encode("ascii")
    p=HERE/"Schedule-2.json"
    assert p.resolve()==p and not p.is_symlink()
    if sys.argv[1:] and not p.exists():
        with p.open("xb") as out:
            out.write(raw)
    if p.exists():
        assert p.read_bytes()==raw
    assert v["savings"][10]["annual"][6]=="91.13"
    print("Schedule-2.json",sha256(raw).hexdigest(),sum(len(s["annual"]) for s in v["savings"]),"annual points")

