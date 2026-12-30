"""From lab, run python -B -I -S pulse33/robustness/capacity/verify.py."""
import csv
from decimal import Decimal as D, localcontext, ROUND_HALF_EVEN
from hashlib import sha256
import json
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parent
LAB = ROOT.parents[2]


def seal():
    for name,base in (("Pins.json",ROOT),("Freeze.json",LAB)):
        for fn,pin in json.loads((ROOT/name).read_bytes()).items():
            path = (base/fn).resolve()
            assert path.is_relative_to(base) and sha256(path.read_bytes()).hexdigest()==pin,fn
    owners = json.loads((ROOT/"Owners.json").read_bytes())
    assert [o["id"] for o in owners]==["robustness","peer_drop","critic"]
    assert len({o["file"] for o in owners})==3
    assert all((ROOT/o["file"]).is_file() for o in owners)
    for md in ROOT.rglob("*.md"):
        for rel in re.findall(r"\]\(([^)]+)\)",md.read_text(encoding="utf-8")):
            link = (md.parent/rel).resolve()
            assert link.is_relative_to(LAB) and link.is_file(),(md,rel)


def challenges(engine,study,report):
    r,panel,rules,calendar,old,hold = engine.prior()
    import evidence
    daily = evidence.daily(r,panel,calendar,report["cases"])
    assert daily.encode("ascii")==(ROOT/"Daily.csv").read_bytes()
    # An in-memory, later volume cliff changes the sale, never the submitted order.
    for cost in r.COSTS:
        sizing = [t for t in evidence.tab("Sizing.csv")
                  if evidence.key(t)==("Long",cost,"40000.00") and t["month"]<="2020-06"]
        units = D(next(t["units"] for t in sizing if t["month"]=="2020-06" and t["name"]=="DOGE"))
        check = calendar[5].exit-r.DAY
        rejected = panel["DOGE"][check]._replace(volume=100*units-1)
        shock = panel | {"DOGE":panel["DOGE"] | {check:rejected}}
        row,attempts,monthly,trades = engine.compare(r,shock,rules,calendar,old,hold,"Long",D(40000),cost)
        assert sizing==list(csv.DictReader(r.lines(attempts).splitlines()))
        assert row["status"]=="withheld" and row["completed_months"]==len(monthly)==5
        assert row["blocked_exit"]=="2020-06-30" and row["blocked_asset"]=="DOGE"
        assert row["open_assets"]==["DOGE","LINK","XRP"] and row["blocked_reason"]=="volume"
        assert row["unattempted_slots"]==231 and len(trades)==14 and row["open_positions"]==3
        assert all(row[k] is None for k in ("end_usd","net_usd","fees_usd","drawdown_pct","excess_hold_usd"))
    # Missing price or support records must stop the archive. No stale or guessed replacement.
    try:
        r.parse(b"date,open,high,low,close\n",b"open_ms,volume,close_ms,trades\n","synthetic")
    except r.DataGap as exc:
        assert str(exc)=="incomplete synthetic"
    else:
        raise AssertionError("missing data admitted")
    # Ties, zero and negative months.
    ex = dict(span="fixture",cost="fixture",budget_usd="40000.00")
    sample = [dict(month=m,change=D(n),excess=D(n)) for m,n in [("a",0),("b",-1),("c",2),("d",2)]]
    none = study.omission(r,ex,sample[:2])
    assert none["best_month"] is None and none["best_relative_month"] is None
    assert none["net_less_best_usd"]==none["excess_less_relative_usd"]=="-1.00"
    tied = study.omission(r,ex,sample)
    assert tied["best_month"]==tied["best_relative_month"]=="c" and tied["net_less_best_usd"]=="1.00"


def main():
    if not (__debug__ and sys.flags.no_site and sys.flags.isolated and sys.dont_write_bytecode):
        raise RuntimeError("Use Python 3.12 -B -I -S")
    seal()
    sys.path.insert(0,str(ROOT))
    import simulate
    from peer_drop import audit,june
    from critic import check
    with localcontext(prec=50,rounding=ROUND_HALF_EVEN):
        report,side = simulate.calculate()
        assert simulate.encoded(report)==(ROOT/"Result.json").read_bytes()
        assert report["research_only"] is True and report["orders"]==0 and report["simulated_fills"]==1408
        for key,value in side.items():
            assert value.encode()==(ROOT/key).read_bytes(),key
        cases = report["cases"]
        assert len(cases)==8 and len(report["followup"])==4
        for c in cases:
            assert c["open_positions"]==0 and not c["unattempted_slots"]
            if c["budget_usd"]=="8.00":
                assert c["status"]=="unfunded" and c["refusal_reasons"]=={"notional":c["months"]*3}
            else:
                assert c["status"]=="settled" and c["mean_goal_met"] is False and c["first_year_goal_met"] is False
                assert (c["excess_quiet_usd"] is None)==(c["span"]=="Long")
        challenges(simulate.model,simulate,report)
    size = audit.run()
    tests = june.run()
    proof = check.run()
    assert size["windows"]==249 and size["verified_slots"]==1416 and tests["perturbations"]==6
    assert proof["cases"]==8 and proof["controls"]==32 and proof["followup_fields"]==48
    print(json.dumps(dict(ok=True,orders=0,capacity_stops_tested=2,sizing=size["verified_slots"],
                         future_and_boundary_probes=size["perturbations"]+tests["perturbations"],**proof),
                     sort_keys=True))


if __name__=="__main__":
    main()

