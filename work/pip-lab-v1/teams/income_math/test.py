"""Independent decimal recurrence, payment threshold and invalid-input checks."""
from decimal import Decimal as D, localcontext, ROUND_HALF_UP, ROUND_CEILING
from fractions import Fraction
from hashlib import sha256
import json
from pathlib import Path
from runpy import run_path
from types import SimpleNamespace
import sys

HERE=Path(__file__).resolve().parent
R=SimpleNamespace(**run_path(str(HERE/"reference.py")))


def money(x):
    return format(D(x).quantize(D(".01"),rounding=ROUND_HALF_UP),"f")


def required_capital(month,points):
    exact=1200*D(month)/D(points)
    return int(exact.to_integral_value(rounding=ROUND_CEILING))


def income_case(t):
    target=int(t["M"])
    balance=int(t["B"])
    amount=required_capital(t["M"],t["r"])
    assert amount==t["capital"] and t["annual"]==12*target
    assert Fraction(t["monthly_pct"])*balance==100*target
    assert Fraction(t["annual_pct"])*balance==1200*target
    assert Fraction(t["eight_monthly_pct"])*8==100*target
    assert t["examples"]=={str(r):required_capital(target,r) for r in (3,4,5,10,20)}
    for orientation,first,last in (("up_first","1.32",".92"),("down_first",".92","1.32")):
        # Discount end-of-month claims to initial dollars. Calculate each
        # withdrawal from remaining present value, then convert it to payment USD.
        invested=D(amount)
        growth=D(1)
        paid=D(0)
        missed=None
        full=0
        partial=D(0)
        month=0
        for year in [first,last]:
            factor=D(year)**(D(1)/12)
            for _ in range(12):
                growth*=factor
                month+=1
                due=target/growth
                if due<=invested:
                    paid+=target
                    invested-=due
                    full+=1
                elif missed is None:
                    missed=month
                    partial=invested*growth
                    paid+=partial
                    invested=D(0)
        assert money(growth*amount)==t["no_draw_end"]
        assert t[orientation]==dict(end=money(invested*growth),paid=money(paid),shortfall=money(24*target-paid),
                                    full_months=full,first_missed=missed,partial=money(partial))
    assert D(t["up_first"]["end"])>=D(t["down_first"]["end"])
    assert D(t["up_first"]["paid"])>=D(t["down_first"]["paid"])


def growth_case(t):
    years=int(t["Y"])
    monthly=D(t["C"])
    target=required_capital(t["M"],t["w"])
    annual=1+D(t["g"])/100
    step=annual**(D(1)/12)
    alone=with_contributions=D(8)
    annuity=D(0)
    for _ in range(12*years):
        alone*=step
        with_contributions=with_contributions*step+monthly
        annuity=annuity*step+1
    assert t["with_additions"]==money(with_contributions) and t["without_additions"]==money(alone)
    assert t["capital"]==target and t["total_added"]==12*years*monthly
    # Avoid classifying an exact $8 * 1.50 = $12 as a failure if the irrational
    # twelfth root was truncated by the independent Decimal calculation.
    exact_base=D(8)*annual**years
    assert abs(alone-exact_base)<D("1e-54")
    lo,hi=-1,1
    while exact_base+hi*annuity<target:
        hi*=2
    while hi-lo>1:
        mid=(hi+lo)//2
        if exact_base+mid*annuity>=target:
            hi=mid
        else:
            lo=mid
    assert t["required"]==hi and t["exceeds_input_limit"] is (hi>1000000)
    assert t["met"] is (monthly>=hi)
    return [money(with_contributions*D(t["w"])/100),money(exact_base*D(t["w"])/100)]


def invalid():
    failures=[]
    template=dict(M="10000",B="12000",r="10")
    grow=dict(M="10000",w="4",Y="30",g="7",C="1000")
    def reject(method,initial,field,value):
        try:
            method(**(initial|{field:value}))
        except ValueError:
            failures.append((field,value))
        else:
            raise AssertionError("accepted "+str(field)+" "+repr(value))
    for method,original in ((R.income,template),(R.growth,grow)):
        for key in original:
            for value in ("","-","1e4"," 3","3.","1.234","NaN","Infinity",None,True):
                reject(method,original,key,value)
        for key in original:
            if key in ("M","B","r","w","Y"):
                for value in ("0","-1"):
                    reject(method,original,key,value)
            if key in ("M","B","Y","C"):
                reject(method,original,key,"1.5")
    for field,limits in dict(M=["1000001"],B=["1000000001"],r=["100.01","0.00"]).items():
        for value in limits:
            reject(R.income,template,field,value)
    for field,limits in dict(w=["100.01","0.00"],Y=["81"],C=["-1","1000001"],
                             g=["-50.01","50.01"]).items():
        for value in limits:
            reject(R.growth,grow,field,value)
    return len(failures)


def verify():
    inputs=R.generate()
    hashes={k:R.bind(k,R.encoded(v),False) for k,v in inputs.items()}
    assert all((HERE/k).is_file() for k in inputs)
    income=inputs["Expected.json"]["cases"]
    growth=inputs["Growth.json"]["cases"]
    with localcontext() as ctx:
        ctx.prec=96
        for case in income:
            income_case(case)
        allowance=[growth_case(case) for case in growth]
        crossings=inputs["Growth.json"]["only_eight"]
        for r,y in crossings.items():
            power=1+D(r)/100
            n=y["first_month"]
            assert 8*power**(D(n-1)/12)<3000000<=8*power**(D(n)/12)
            years=y["whole_years"]
            assert 8*power**(years-1)<3000000<=8*power**years
            assert abs(8*power**D(y["years"])-3000000)<D("0.01")
        assert growth[0]["required"]==2566 and growth[0]["with_additions"]=="1169513.50"
        assert [x["required"] for x in growth[12:14]]==[0,1]
        assert [x["without_additions"] for x in growth[12:14]]==["12.00","12.00"]
        assert income[11]["capital"]==120000
        assert income[5]["up_first"]["shortfall"]=="0.00" and income[5]["down_first"]["first_missed"]==20
    return dict(specifications=R.PLANS,references=hashes,
                methods={k:sha256((HERE/k).read_bytes()).hexdigest() for k in ("reference.py","test.py")},
                counts=dict(income=len(income),cash_paths=2*len(income),growth=len(growth),invalid=invalid()),
                annual_amounts_order="Growth cases in array order. USD pairs with and without additions times w / 100.",
                annual_amounts=allowance)


if __name__=="__main__":
    if not (__debug__ and sys.version_info[:2]==(3,12) and sys.flags.isolated and sys.flags.no_site
            and sys.dont_write_bytecode and sys.argv[1:] in ([],["--save"])):
        raise SystemExit("Use Python 3.12 -I -B -S test.py [--save]")
    result=verify()
    raw=(json.dumps(result,sort_keys=True,ensure_ascii=True,indent=2)+"\n").encode("ascii")
    print("PASS",result["counts"])
    print("Checked.json",R.bind("Checked.json",raw,bool(sys.argv[1:])))

