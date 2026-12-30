"""Offline receipt and independent cross-checks. No network, orders, mutable caches or writes."""
import csv
from decimal import Decimal as D, localcontext, ROUND_HALF_EVEN
import hashlib
import json
from pathlib import Path
import re
import sys

HERE=Path(__file__).resolve().parent
LAB=HERE.parents[1]


def read(name):
    return json.loads((HERE/name).read_bytes())


def pins():
    for file,base in (("Freeze.json",LAB),("Pins.json",HERE)):
        for key,pin in read(file).items():
            f=(base/key).resolve()
            assert f.is_relative_to(base) and hashlib.sha256(f.read_bytes()).hexdigest()==pin, key
    owners=read("Owners.json")
    assert [r["id"] for r in owners]==["robustness","peer_drop","critic"]
    assert all((HERE/r["file"]).is_file() for r in owners)
    for md in HERE.rglob("*.md"):
        for ref in re.findall(r"\]\(([^)]+)\)",md.read_text(encoding="utf-8")):
            if ref.startswith("https://"):
                continue
            p=(md.parent/ref).resolve()
            assert p.is_relative_to(LAB) and p.is_file(),(md.name,ref)


def controls(r):
    rule=r.Rule(D(1),D(1),D(10),D(1))
    assert r.units(D(".80"),D(1),D(".002"),rule)==0
    assert r.refusal(D(1),D(1),rule,D(100)) is None
    assert r.refusal(D(1),D(1),rule,D("99.999"))=="volume"
    assert r.refusal(D(1),D(".99"),rule,D(1000))=="notional"
    assert r.refusal(D("1.5"),D(1),rule,D(1000))=="quantity"
    # Future changes cannot change a rank. Equal scores are broken alphabetically.
    items={s:{r.FIRST+i*r.DAY:r.Bar(D(1),D(1),D(100)) for i in range(31)}
           for s in reversed(r.SYMBOLS)}
    signal=r.FIRST+28*r.DAY
    assert r.rank(items,signal)==(r.SYMBOLS[:3],r.SYMBOLS[:3])
    items["ADA"][signal+r.DAY]=r.Bar(D(1),D(".01"),D(100))
    assert r.rank(items,signal)[0]==r.SYMBOLS[:3]
    items["ADA"][signal]=r.Bar(D(1),D(".01"),D(100))
    low,high=r.rank(items,signal)
    assert "ADA" not in low and high[0]=="ADA"


def compare_first(result):
    original=read("First.json")
    assert len(original["withheld"])==2
    complete=[dict(t) for t in result["cases"] if t["status"]!="withheld"]
    for t in complete:
        assert t.pop("completed_months")==t["months"] and t.pop("open_positions")==0
    # Initial log is cost-major; the delivery groups both costs under each budget.
    def key_for(case):
        return tuple(case[k] for k in ("span","cost","budget_usd","strategy"))
    assert len(set(map(key_for,complete)))==len(complete)==38
    assert sorted(complete,key=key_for)==sorted(original["settled_or_inactive"],key=key_for)
    held=[r for r in result["cases"] if r["status"]=="withheld"]
    assert len(held)==2
    for row in held:
        key="|".join((row["span"],row["cost"],str(int(D(row["budget_usd"]))),row["strategy"]))
        assert original["withheld"][key]=="unsupported sale DOGE 2020-06-30 volume"
        assert row["blocked_reason"]=="volume" and row["blocked_asset"]=="DOGE"
        assert row["open_positions"]==3 and row["completed_months"]==5
        assert (row["refused"],row["completed_sales"],row["simulated_fills"])==(3,12,27)
        assert all(row[k] is None for k in ("fees_usd","net_usd","end_usd","drawdown_pct","monthly_net_usd"))


def main():
    if not (__debug__ and sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode):
        raise RuntimeError("use Python 3.12 -B -I -S")
    pins()
    sys.path.insert(0,str(HERE))
    import simulate
    from peer_drop import audit
    from critic import check
    with localcontext(prec=50, rounding=ROUND_HALF_EVEN):
        controls(simulate.r)
        result,files=simulate.calculate()
    serialized=json.dumps(result,separators=(",",":"),ensure_ascii=True,allow_nan=False)+"\n"
    assert serialized.encode("ascii")==(HERE/"Result.json").read_bytes()
    for name,content in files.items():
        assert content.encode("utf-8")==(HERE/name).read_bytes(),name
    assert result["research_only"] is True and result["orders"]==0
    compare_first(result)
    verified=audit.run()
    challenge=check.run()
    assert verified["missing"]==0 and verified["rows"]==31044 and verified["ranked_slots"]==498
    cases=result["cases"]
    assert len(cases)==challenge["cases"]==40
    assert len(result["followup"])==challenge["followup"]==2
    assert result["simulated_fills"]==challenge["simulated_fills"]==3330
    assert sum(t["completed_sales"] for t in cases)==challenge["completed_sales"]==1662
    assert len(list(csv.DictReader(files["Settled.csv"].splitlines())))==1662
    for budget,bounds in verified["capacity"].items():
        group=[t for t in cases if D(t["budget_usd"])==D(budget)]
        assert sum(t["completed_sales"] for t in group)==bounds["sales"]
        assert sum(t["refused"] for t in group)==bounds["blocked"]
        assert sum(t["open_positions"] for t in group)==bounds["open_at_halt"]
        assert sum(t["simulated_fills"] for t in group)==bounds["buys"]+bounds["sales"]
        assert sum(t["status"]=="withheld" for t in group)==bounds["unresolved"]
    assert all(not t["mean_goal_met"] and not t["first_year_goal_met"] for t in cases)
    assert all(x["omitted"]=="XLM" and D(x["net_less_best_month_usd"])<0 for x in result["followup"])
    print(json.dumps(dict(status="verified",research_only=True,orders=0,cases=challenge["cases"],
                     withheld=2,slots=verified["ranked_slots"],checked_bars=verified["rows"],
                     fills=challenge["simulated_fills"],sales=challenge["completed_sales"],
                     omissions=challenge["followup"]),sort_keys=True))


if __name__=="__main__":
    main()
