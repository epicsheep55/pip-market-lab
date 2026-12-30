"""PIP-196 stand-alone reference. Geometric growth from the original $8 only."""
from decimal import Decimal as D, localcontext, ROUND_HALF_UP
from hashlib import sha256
from pathlib import Path
import json
import re
import sys

HERE=Path(__file__).resolve().parent
PLAN=HERE.parents[1]/"income_lab/Compounding.md"
PIN="f319a7b60eabf9dd72917bebf01ccd2f0f41a8626d24f694709941636364ccb2"
INPUTS=[
    (str(m),"1",str(y),str(f)) for f in (20,100,1) for y in (20,10) for m in (4000,10000)
]+[
    ("4347","1.15","20","20"),("4348","1.15","20","20"),("23","1.15","20","20"),
    ("4000","3.33","20","50"),("10000","0.37","15","25"),("10000","0.01","80","99"),
    ("1","10","80","1"),("1000000","0.01","1","1"),("1","0.01","1","100"),
    ("8000","2.50","30","50"),("4000","10.00","1","20"),("4000","0.50","40","25"),
]


def digest(b):
    return sha256(b).hexdigest()


def parse(s,lo,hi,places):
    if type(s)!=str or not re.fullmatch("[0-9]{1,7}"+(r"(?:\.[0-9]{1,2})?" if places else ""),s):
        raise ValueError("invalid number")
    n=D(s)
    if not lo<=n<=hi:
        raise ValueError("outside interval")
    return n


def fmt(x,n=2):
    y=x.quantize(D(1).scaleb(-n),rounding=ROUND_HALF_UP)
    return format(abs(y) if not y else y,"f")


def pace(m,points,years):
    units=int(points*100)
    k=-(-(10000*m)//units)
    assert (k-1)*units<10000*m<=k*units
    continuous=(D(k)/8).ln()/years
    annual=continuous.exp()-1
    monthly=(continuous/12).exp()-1
    return k,annual,monthly


def example(M,j,Y,f):
    m=int(parse(M,1,10**6,False))
    points=parse(j,D(".01"),10,True)
    years=int(parse(Y,1,80,False))
    fraction=parse(f,1,100,True)/100
    capital,a,g=pace(m,points,years)
    snapshot=D(1000)
    risky=snapshot*fraction
    steady=snapshot-risky
    core_rate=(D("1.05").ln()/12).exp()-1
    needed=snapshot*g
    core_gain=steady*core_rate
    growth_gain=needed-core_gain
    growth_rate=growth_gain/risky
    endpoints={}
    for n in (4000,10000):
        k,u,v=pace(n,points,years)
        endpoints[str(n)]=dict(capital=k,annual_pct=fmt(u*100,10),monthly_pct=fmt(v*100,10),
                               growth_pct=fmt((v-(1-fraction)*core_rate)*100/fraction,10))
    return dict(M=M,j=j,Y=Y,f=f,capital=capital,withdrawal_capital=300*m,
                annual_pct=fmt(a*100,10),monthly_pct=fmt(g*100,10),
                core_pct=fmt(core_rate*100,10),growth_pct=fmt(growth_rate*100,10),
                core=fmt(steady),growth=fmt(risky),core_gain=fmt(core_gain),growth_gain=fmt(growth_gain),
                gain=fmt(needed),end=fmt(snapshot+needed),terminal_monthly=fmt(capital*points/100),
                target_already_at_snapshot=capital<=snapshot,
                upside_gain=fmt(core_gain+risky/10),downside_gain=fmt(core_gain-risky/10),endpoints=endpoints)


def generate():
    assert PLAN.resolve()==PLAN and not PLAN.is_symlink() and digest(PLAN.read_bytes())==PIN
    with localcontext() as ctx:
        ctx.prec=95
        return dict(plan=PIN,start=8,snapshot=1000,core_annual_pct="5",growth_sensitivity_pct=["10","-10"],
                    withdrawal_pct="4",cases=[example(*v) for v in INPUTS])


def encode(obj):
    return (json.dumps(obj,sort_keys=True,separators=(",",":"),ensure_ascii=True)+"\n").encode("ascii")


def verify_or_save(name,data,save):
    p=HERE/name
    assert p.resolve()==p and not p.is_symlink()
    if save and not p.exists():
        with p.open("xb") as file:
            file.write(data)
    if p.exists():
        assert p.read_bytes()==data,"name in use"
    return digest(data)


if __name__=="__main__":
    if not (__debug__ and sys.version_info[:2]==(3,12) and sys.flags.isolated and sys.flags.no_site
            and sys.dont_write_bytecode and sys.argv[1:] in ([],["--save"])):
        raise SystemExit("Use Python 3.12 -I -B -S compound.py [--save]")
    values=generate()
    print("Compounding.json",len(values["cases"]),verify_or_save("Compounding.json",encode(values),bool(sys.argv[1:])))

