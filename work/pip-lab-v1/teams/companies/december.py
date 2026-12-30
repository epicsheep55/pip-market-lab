"""Four published market-close references. No adjustments to the original outputs."""
import csv,sys,io,json
from datetime import date
from pathlib import Path
from decimal import Decimal as D, localcontext
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
from report import parse_rows, read, load, sha, digests, enc, save, require, PINNED, OUTPUTS
from annual_signal import YIELD

def diagnostic():
    pins=load("Inputs.json")
    require(sha(read("Inputs.json"))=="6bae29f0fc4a02a35d21138d2647e4bcf7c9234c7fbef4a7ccc3a4b138322d35" and
            digests(PINNED)==pins["files"],"changed inputs")
    require(sha(read("Checks.csv"))=="39fb9f108abedec309692303eb1aaae521eb135c77e7d9a050521123e2032875","changed checks")
    rows=load("DecemberInputs.json")
    reports=list(parse_rows())
    require([(r['symbol'],r['close_day']) for r in rows]==
            [(s,t) for t in ("2024-12-31","2025-12-31")for s in ("GOOGL","NVDA")],"coverage")
    result=[]
    prices={}
    for r in rows:
        when=date.fromisoformat(r['close_day'])
        symbol=r["symbol"]
        require(when<date.fromisoformat(r['publication']),"later price reference")
        require(r["reference"].startswith("https://www.sec.gov/Archives/edgar/data/"),"unidentified source")
        close=D(r['reported_price'])
        require(close>0 and close.is_finite() and close.as_tuple().exponent==-2,"price")
        relevant=[(f,m) for f,m,*_ in reports if f.ticker==symbol and f.filed<when]
        filing,scale=max(relevant,key=lambda pair:pair[0].filed)
        require((when-filing.filed).days <=395,"stale filing")
        # Both dates follow the last named split for each company.
        if symbol=="NVDA":
            require(when>=date.fromisoformat(load("nvidia/Facts.json")["split"]["trading_on_new_basis"]),"split")
        last=filing.now
        denominator=D(last.diluted_shares)*scale*close
        ratio=D(last.cash)/denominator
        require((ratio>=YIELD)==(close<=filing.boundary(scale)),"cent breakpoint")
        prices[symbol,when.year]=close
        result.append(dict(symbol=symbol,close_day=r['close_day'],annual_fiscal_label=last.year,
                           filed=filing.filed.isoformat(),cash_millions=last.cash,
                           denominator_shares_millions=last.diluted_shares*scale,
                           annual_conditions=all(filing.tests().values()),reported_close=str(close),
                           maximum_passing_cent_price=str(filing.boundary(scale)),
                           cash_ratio_pct=f"{ratio*100:.8f}",ratio_pass=ratio>=YIELD,
                           raw_close_change_pct=None if when.year==2024 else f"{(close/prices[symbol,2024]-1)*100:.8f}"))
    obj={"inputs":digests(("DecemberInputs.json","december.py","Inputs.json",*OUTPUTS)), "calculation":result,
         "limits":"Later publications. Prices are retrospective references only. Unadjusted change excludes dividends, fees and execution. No decisions, transactions or earnings."}
    return enc(obj)

if __name__=="__main__":
    require(sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode and __debug__
            and sys.version_info[:2]==(3,12),"Python 3.12 -B -I -S")
    require(sys.argv[1:] in (["save"],["check"]),"stage")
    with localcontext() as ctx:
        ctx.prec=60
        outputs=diagnostic()
    if sys.argv[1:]==["save"]:save("December.json",outputs)
    require(read("December.json")==outputs,"output changed")
    print("verified",sha(outputs))
