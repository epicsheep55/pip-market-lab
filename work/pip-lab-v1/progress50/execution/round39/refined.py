"""Independent comparison against the pinned precision follow-up."""
from collections import Counter
from contextlib import redirect_stdout
from decimal import Decimal, Context, localcontext, Inexact
from fractions import Fraction
from hashlib import sha256
import io, json, re, runpy, sys
from pathlib import Path

HERE=Path(__file__).resolve().parent
PAIR=runpy.run_path(str(HERE/"paired.py"))
KIT=PAIR["driver"]["api"]
SEED=PAIR["seed"]
COPY=PAIR["defs"]["COPY"]
ORDER=PAIR["defs"]["ORDER"]
OLD,REV=PAIR["defs"]["OLD"],PAIR["defs"]["NEW"]
FIX="b9b7930a2aa183ee7655d90adf9adc81f5956e943dd484919183fa188eeaf496"
SOURCES=(("before",OLD),("revision",REV),("refined",FIX))


def impact(api):
    counts=Counter()
    rows=json.loads((HERE/"fee_room/Results.json").read_bytes())["cases"]
    assert len(rows)==72
    for record in rows:
        value=Decimal(record["priceImpact"])
        text=record["priceImpactPct"]
        assert record["before_all"][0] in ("keep","hold")
        valid=0<len(text)<=40 and re.fullmatch(r"-?[0-9]+(?:\.[0-9]+)?(?:[eE][+-]?[0-9]{1,3})?",text)
        if valid:
            # Rational oracle, independent of Decimal arithmetic, context and formatting limits.
            a,b=Fraction(value),Fraction(text)*100
            valid=(max(abs(a),abs(b))<=1 and a*b>=0 and abs(a-b)<=Fraction(1,1000000))
        expected="keep" if valid else "hold"
        sample=SEED["seed"]("stress",expected,"synthetic","preserved impact evidence")
        sample[record["leg"]].update(priceImpact=value,priceImpactPct=text)
        for mode,ctx in (("default",Context()),("low",Context(prec=3)),
                         ("restricted",Context(prec=7,Emin=-95,Emax=96)),
                         ("trap",Context(prec=28,traps=[Inexact]))):
            with localcontext(ctx):
                result=KIT["verdict"](api,sample)[0]
            assert result==expected,(record["id"],mode,result)
            assert not (result=="keep" and record["before_all"][0]=="hold")
            counts[result]+=1
        counts["representation_hold_removed"]+=int(expected!=record["expected"][0])
    return counts


def extra_impact(readers):
    controls=Counter()
    for side in ("buy","sale"):
        for raw,legacy,ok in (
            ("0.25"+"0"*63,"0.0025",True),("1e-1025","0",True),
            ("1e-2000","-1e-999",False),("-1e-2000","-1e-999",True),
            ("0.000001"+"0"*2000+"1","0",False),
            ("1."+"0"*2000+"1","0.01",False),
            ("-1."+"0"*2000+"1","-0.01",False),
            ("-0.0","0",True),("0","1e-999",True)):
            row=SEED["seed"]("boundary","keep","consistent","synthetic")
            row[side].update(priceImpact=Decimal(raw),priceImpactPct=legacy)
            got=tuple(KIT["verdict"](h,row)[0]=="keep" for h in readers)
            assert got[2]==ok and not(got[2] and not got[0]),(raw,legacy,got)
            controls["".join("K" if x else "H" for x in got)]+=1
    return controls


def fees(readers):
    with redirect_stdout(io.StringIO()):
        fixture=runpy.run_path(str(HERE/"exact_units/test.py"))["fixture"]
    counts=Counter()
    cases=0
    for side in ("buy","sale"):
        for mint in ("omit",None,"src","dst",False,7,[],{},"",SEED["W"]):
            for amount in ("omit","0",0):
                row=fixture(side,"output",0,1000003,mint,amount)
                got=tuple(KIT["verdict"](h,row)[0]=="keep" for h in readers)
                assert got==(True,True,mint in ("omit",None,"src","dst")),(side,mint,got)
                counts["zero_rate_held" if not got[2] else "zero_rate_retained"]+=1
                cases+=1
        for gross in (269,270,271):
            for mint in ("src","dst"):
                for amount in ("exact","omit"):
                    row=fixture(side,"output",37,gross,mint,amount)
                    got=tuple(KIT["verdict"](h,row)[0]=="keep" for h in readers)
                    assert got==(True,amount=="omit" or mint=="dst" or gross<271,
                                 amount=="omit" or mint=="dst")
                    counts["rounded_held" if not got[2] else "rounded_retained"]+=1
                    cases+=1
    assert cases==84
    return counts


def fixed_state():
    before,new=(PAIR["driver"]["Synthetic"](COPY/name/ORDER,pin) for name,pin in (SOURCES[0],SOURCES[2]))
    result=PAIR["run"](readers=(before,new))
    assert result["pairs"]==1694 and result["original_holds_promoted"]==0
    return result


def run():
    readers=[KIT["isolate"](COPY/name/ORDER,pin) for name,pin in SOURCES]
    return dict(sources=dict(SOURCES),precision=impact(readers[2]),representation=extra_impact(readers),
                fees=fees(readers),caller=fixed_state(),observations=0)


if __name__=="__main__":
    assert __debug__ and sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode
    print(json.dumps(run(),indent=2,sort_keys=True))
