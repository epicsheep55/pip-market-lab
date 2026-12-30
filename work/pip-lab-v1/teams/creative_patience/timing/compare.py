"""Compare sealed independent data with lead evidence, then measure overlap."""
from pathlib import Path
from datetime import datetime,UTC
from itertools import combinations
import csv
import json
import sys
import hashlib

HERE=Path(__file__).resolve().parent
MAIN=HERE.parent
BASE=("window","cost","mode","basket")
NAMES="ADA ATOM BNB BTC DOGE ETC ETH LINK LTC TRX XLM XRP".split()


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def records(path):
    with path.open(encoding="utf-8-sig",newline="") as file:
        return list(csv.DictReader(file))


def indexed(path,fields):
    rows=records(path)
    out={tuple(r[k] for k in fields):r for r in rows}
    assert len(out)==len(rows)
    return out


def compare(own,lead,extra,columns,alias=None):
    a=indexed(HERE/own,BASE+extra)
    b=indexed(MAIN/lead,BASE+extra)
    assert set(a)==set(b)
    alias=alias or {}
    for key,row in a.items():
        for k in columns:
            assert row[k]==b[key][alias.get(k,k)],(key,k,row[k],b[key][alias.get(k,k)])
    return dict(rows=len(a),keys=list(BASE+extra),fields_checked=columns,aliases=alias),a,b


def overlap(labels):
    # Exact set packing over twelve names. Disjoint selections still share dates.
    sets=[set(b.split("+")) for b in labels]
    possible={0}
    for names in sets:
        mask=sum(1<<NAMES.index(n) for n in names)
        possible.update({prior|mask for prior in possible if prior&mask==0})
    return dict(baskets=len(labels),pairs=len(labels)*(len(labels)-1)//2,
                shared_pairs=sum(bool(a&b) for a,b in combinations(sets,2)),
                max_disjoint=max(s.bit_count() for s in possible)//3,
                containing={n:sum(n in b for b in sets) for n in NAMES})


def verify():
    provenance=json.loads((HERE/"Receipt.json").read_bytes())
    for name,sha in provenance["sha256"].items():
        assert digest(HERE/name)==sha
    result={}
    result["paths"],a,b=compare("Cases.csv","Accounts.csv",(),
        "sales final net costs rejected stops without_best best lot_days held_days below_buy below_sale".split(),
        dict(best="best_gain",below_buy="below_min_buys",below_sale="below_min_sales"))
    result["sales"],events,_=compare("Events.csv","Sales.csv",("sequence",),
        "ticker entry exit reason stake gross net cash costs fixed credit realized elapsed below_min_buy below_min_sale".split())
    result["refusals"],refusals,_=compare("Refused.csv","Denied.csv",("date","ticker"),
        ["cash","settled"],dict(cash="free"))
    assert all(row["cash_short"]==row["cap_short"]=="0" and row["tenth_short"]=="1" for row in refusals.values())
    assert all(row["below_min_buy"]=="1" for row in events.values())
    assert all(row["missing"]==row["unpriced_exits"]==row["open_final"]=="0" for row in b.values())
    differing=0
    for key,row in a.items():
        top=int(row["largest_contribution"])
        net=int(row["net"])
        mandatory=net-top
        positive_only=net-max(0,top)
        assert int(row["weakest_deletion"])==mandatory
        assert int(b[key]["without_top_name"])==positive_only
        if mandatory!=positive_only:
            assert top<0 and mandatory<0 and positive_only<0
            differing+=1
    result["deletion_convention"]=dict(rows_with_all_negative_names=differing,
        possible_sign_changes=0,asserted_both_formulas=len(a),
        independent="Subtract the largest name, even if all lost",
        lead="Subtract the largest positive name, or zero")
    screens=indexed(MAIN/"Screen.csv",BASE)
    assert len(screens)==12
    for (w,c,m,basket),row in screens.items():
        assert basket=="BNB+BTC+ETH"
        assert int(row["final"])==8_000_000 and int(row["sales"])==int(row["net"])==0
        assert int(row["rejected"])==3*({"early":48,"later":35}[w] if m=="Wait" else 1)
    result["screen_rows"]=len(screens)
    across=records(HERE/"Across.csv")
    result["overlap"]={}
    for mode in ("Wait","Once","Hold"):
        rows=[r for r in across if r["mode"]==mode]
        result["overlap"][mode]={spec:overlap([r["basket"] for r in rows if spec=="all" or r[spec]=="1"])
            for spec in ("all","positive","without_best","without_any_name")}
    result["later_wait_vs_same_hold"]={}
    for c in ("standard","stress"):
        rows=[r for (w,cost,m,b),r in a.items() if w=="later" and m=="Wait" and cost==c]
        result["later_wait_vs_same_hold"][c]=dict(
            beat=sum(int(r["vs_Hold"])>0 for r in rows),
            lost=sum(int(r["vs_Hold"])<0 for r in rows),
            tied=[r["basket"] for r in rows if int(r["vs_Hold"])==0],
            denied_positive=sum(int(r["net"])>0 and int(r["rejected"])>0 for r in rows))
    files=["compare.py","Receipt.json","../Accounts.csv","../Sales.csv","../Denied.csv","../Screen.csv"]
    result["sha256"]={name:digest(HERE/name) for name in files}
    return result


if __name__=="__main__":
    if not __debug__ or sys.version_info[:2]!=(3,12) or sys.argv[1:] not in (["save"],["check"]):
        raise SystemExit("Use Python 3.12, choose save or check.")
    data=verify()
    target=HERE/"Comparison.json"
    if sys.argv[1]=="save":
        with target.open("x",encoding="utf-8",newline="\n") as out:
            json.dump(dict(utc=datetime.now(UTC).isoformat(),**data),out,indent=2)
            out.write("\n")
    else:
        prior=json.loads(target.read_bytes())
        prior.pop("utc")
        assert prior==data
    print({k:data[k]["rows"] for k in ("paths","sales","refusals")})
    print(data["overlap"]["Wait"])
