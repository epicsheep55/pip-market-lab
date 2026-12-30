"""PIP-196 exact integer powers certify both rounded endpoints without logs."""
from fractions import Fraction as Q
from functools import lru_cache
from pathlib import Path
from runpy import run_path
from types import SimpleNamespace
import json
import sys

HERE=Path(__file__).resolve().parent
A=SimpleNamespace(**run_path(str(HERE/"compound.py")))
S=10**24


@lru_cache(maxsize=None)
def bounds(numerator,denominator,months):
    # Find floor(S * (numerator/denominator)^(1/months)) with integer powers.
    rhs=numerator*pow(S,months)
    high=S<<(numerator.bit_length()//months+2)
    low=0
    while high-low>1:
        t=(low+high)//2
        if pow(t,months)*denominator>rhs:
            high=t
        else:
            low=t
    if pow(low,months)*denominator==rhs:
        high=low
    assert pow(low,months)*denominator<=rhs<=pow(high,months)*denominator
    return Q(low,S)-1,Q(high,S)-1


def expected(lo,hi=None,digits=2):
    if hi is None:
        hi=lo
    assert lo<=hi
    factor=10**digits
    def quantize(value):
        units=int(abs(value)*factor+Q(1,2))
        return ("-" if value<0 and units else "")+f"{units//factor}.{units%factor:0{digits}d}"
    assert quantize(lo)==quantize(hi)
    return quantize(lo)


def pace(m,j,years,core,risky):
    need=Q(100*m,j)
    k=need.numerator//need.denominator+int(need.denominator!=1)
    a,b=bounds(k,8,years)
    x,y=bounds(k,8,12*years)
    u,v=bounds(105,100,12)
    low=1000*x-core*v
    high=1000*y-core*u
    return dict(capital=k,annual_pct=expected(100*a,100*b,10),monthly_pct=expected(100*x,100*y,10),
                growth_pct=expected(100*low/risky,100*high/risky,10),
                gain=expected(1000*x,1000*y),growth_gain=expected(low,high),end=expected(1000+1000*x,1000+1000*y))


def check(row):
    m,j,years,f=int(row["M"]),Q(row["j"]),int(row["Y"]),Q(row["f"])
    risky=f*10
    core=1000-risky
    u,v=bounds(105,100,12)
    expected_fields=pace(m,j,years,core,risky)
    capital=expected_fields["capital"]
    expected_fields.update(withdrawal_capital=12*m*25,core=expected(core),growth=expected(risky),
        core_pct=expected(100*u,100*v,10),core_gain=expected(core*u,core*v),
        target_already_at_snapshot=capital<=1000,terminal_monthly=expected(capital*j/100),
        upside_gain=expected(core*u+risky/10,core*v+risky/10),
        downside_gain=expected(core*u-risky/10,core*v-risky/10))
    for key,value in expected_fields.items():
        assert row[key]==value and type(row[key]) is type(value),(key,row[key],value)
    assert set(row["endpoints"])=={"4000","10000"}
    for name,sub in row["endpoints"].items():
        answers=pace(int(name),j,years,core,risky)
        assert sub=={k:answers[k] for k in ("capital","annual_pct","monthly_pct","growth_pct")}
    if f==100:
        assert row["growth_pct"]==row["monthly_pct"] and row["growth_gain"]==row["gain"]
        assert row["core_gain"]=="0.00"


def suite():
    payload=A.generate()
    raw=A.encode(payload)
    assert (HERE/"Compounding.json").read_bytes()==raw
    cases=payload["cases"]
    for row in cases:
        check(row)
    for idx in range(4):
        primary=cases[idx]
        for shift in (4,8):
            other=cases[idx+shift]
            assert all(primary[k]==other[k] for k in ("M","Y","j","annual_pct","monthly_pct","capital","gain"))
    assert cases[12]["capital"]==378000 and cases[13]["capital"]==378087
    assert cases[18]["growth_pct"].startswith("-") and cases[18]["target_already_at_snapshot"]
    assert cases[0]["upside_gain"]=="23.26" and cases[0]["downside_gain"]=="-16.74"
    invalid=0
    template=dict(M="10000",j="1",Y="20",f="20")
    for field,values in dict(M=["0","1.5","1000001"],j=["0","0.00","10.01","-1","0.001"],
                             f=["0","0.99","100.01"],Y=["0","81","20.5"]).items():
        for bad in ("","-","1e1","1.","NaN","Infinity",True,None,*values):
            try:
                A.example(**(template|{field:bad}))
            except ValueError:
                invalid+=1
            else:
                raise AssertionError("invalid input accepted")
    return dict(plan=payload["plan"],fixture=A.digest(raw),
                methods={s:A.digest((HERE/s).read_bytes()) for s in ("compound.py","compound_test.py")},
                cases=len(cases),both_targets_checked=2*len(cases),all_growth=sum(t["f"]=="100" for t in cases),
                invalid=invalid,proof="Scaled integer powers enclose each root to 24 decimal places.")


if __name__=="__main__":
    if not (__debug__ and sys.version_info[:2]==(3,12) and sys.flags.isolated and sys.flags.no_site
            and sys.dont_write_bytecode and sys.argv[1:] in ([],["--save"])):
        raise SystemExit("Use Python 3.12 -I -B -S compound_test.py [--save]")
    report=suite()
    print("PASS",report["cases"],"cases,",report["invalid"],"rejections")
    print("Compounding-check.json",A.verify_or_save("Compounding-check.json",A.encode(report),bool(sys.argv[1:])))

