"""PIP-197 compare the two $40,000 ticket sizes using independently reconciled aggregates."""
import json
from decimal import Decimal
from hashlib import sha256
from pathlib import Path
import sys

HERE=Path(__file__).resolve().parent
BASE=HERE.parent/"scale_question"
PINS={"Accounts.json":"f6945afd4d8afbb888bc1185d42b277cb4a8dd29e5e44174c24efc61756bc2fa",
      "Monthly.json":"1bf6634e2c832e91fde248e1f1adc138be5a24d764b5ac5fd263780ad3c2b171"}
FEES={"free":0,"lower":310,"standard":3100,"higher":6200}
PRINCIPAL={"small":620000,"idle":620000,"scaled":3100000000}
PERIODS={"validation":("2025-08","2025-09","2025-10","2025-11","2025-12","2026-01"),
         "later":("2026-02","2026-03","2026-04","2026-05","2026-06","2026-07")}
USD=1_000_000


def read(name):
    p=BASE/name
    assert p.resolve()==p and not p.is_symlink() and p.is_file()
    b=p.read_bytes()
    assert sha256(b).hexdigest()==PINS[name]
    return json.loads(b)


def signed(v):
    assert type(v) is int
    cents=(abs(v)+5000)//10000
    sign="\u2212" if v<0 else "+" if v>0 else ""
    return sign+"$"+f"{cents//100:,}.{cents%100:02d}"


def sample():
    accounts,monthly=map(read,PINS)
    assert len(accounts)==24 and len(monthly)==144
    buckets={}
    for period,labels in PERIODS.items():
        for rate,fixed in FEES.items():
            records={}
            series={}
            for profile,principal in PRINCIPAL.items():
                def matches(r):
                    return (r["case"],r["window"],r["rate"])==(profile,period,rate)
                (acct,)=[r for r in accounts if matches(r)]
                rows=sorted(filter(matches,monthly),key=lambda r:r["month"])
                assert tuple(r["month"] for r in rows)==labels
                opening=USD*(8 if profile=="small" else 40000)
                assert acct["start"]==opening and acct["principal"]==principal
                # The excluded small-account sequence runs past a funding stop.
                # Both displayed $40k budgets must fund every modeled purchase.
                stop=1784354400 if (profile,period,rate)==("small","later","higher") else None
                assert acct["n"]==124 and acct["first_block"]==stop
                exposure=principal+fixed
                previous_cash=book=opening
                for row in rows:
                    assert row["opening"]==book
                    assert row["open_cost"] in (0,exposure)
                    # Raw cash includes outlays for purchases open across the month boundary.
                    assert row["cash_end"]==previous_cash+row["credits"]-row["debits"]
                    assert row["end"]==row["cash_end"]+row["open_cost"]
                    assert row["net"]==row["end"]-book
                    assert row["credits"]-exposure*row["n"]==row["net"]
                    previous_cash=row["cash_end"]
                    book=row["end"]
                assert book==previous_cash
                assert acct["budget_end"]==(None if stop else book)
                for field in ("credits","debits","n","net"):
                    assert sum(row[field] for row in rows)==acct[field]
                assert acct["net"]==acct["credits"]-acct["debits"]==book-opening
                assert acct["debits"]==124*exposure
                assert acct["fixed_only"]==acct["gross"]-248*fixed
                assert acct["proportional_only"]-248*fixed==acct["net"]
                assert acct["no_sale_net"]==acct["net"]-max(0,acct["best_sale"])
                assert acct["best_month"]==max(0,max(row["net"] for row in rows))
                assert acct["no_month_net"]==acct["net"]-acct["best_month"]
                assert acct["negative_months"]==sum(row["net"]<0 for row in rows)
                assert acct["positive_months"]==sum(row["net"]>0 for row in rows)
                assert acct["above_fixed"]==sum(row["net"]*100>opening for row in rows)
                records[profile]=acct
                series[profile]=[row["net"] for row in rows]
            assert series["small"]==series["idle"]
            idle,large=records["idle"],records["scaled"]
            assert idle["n"]==large["n"]==124 and large["start"]==idle["start"]==40000*USD
            assert 10000*large["principal"]==775*large["start"]
            values={k:large[k] for k in ("net","sol","negative_months","above_fixed","no_sale_net","no_month_net")}
            values.update(idle=idle["net"],months=series["scaled"])
            formatted={k:signed(v) for k,v in values.items() if k not in ("months","above_fixed","negative_months")}
            formatted.update(months=list(map(signed,values["months"])))
            names=["Aug","Sep","Oct","Nov","Dec","Jan"] if period=="validation" else ["Feb","Mar","Apr","May","Jun","Jul"]
            buckets[period+"/"+rate]=dict(raw=values,signed=formatted,labels=names,dates=labels,
                                           fixed_fees_each_microdollars=248*fixed)
    return dict(pins=PINS,microdollars_per_dollar=USD,cases=buckets,
                excluded_unfunded="small/later/higher",first_block=1784354400)


if __name__=="__main__":
    if not (__debug__ and sys.version_info[:2]==(3,12) and sys.flags.isolated and sys.flags.no_site
            and sys.dont_write_bytecode and sys.argv[1:] in ([],["--save"])):
        raise SystemExit("Use Python 3.12 -I -B -S sample_ref.py [--save]")
    result=sample()
    output=(json.dumps(result,sort_keys=True,separators=(",",":"))+"\n").encode("ascii")
    target=HERE/"Samples.json"
    assert target.resolve()==target and not target.is_symlink()
    if sys.argv[1:] and not target.exists():
        with target.open("xb") as stream:stream.write(output)
    if target.exists():
        assert target.read_bytes()==output
    print("Samples.json",sha256(output).hexdigest())
    for name,row in result["cases"].items():
        print(name,ascii(row["signed"]))

