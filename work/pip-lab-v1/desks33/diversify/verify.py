"""Offline, read-only integrity and ledger verification. CPython 3.12 -B -I -S."""
import hashlib
import json
from decimal import Decimal as D
from pathlib import Path
import re
import sys

HOME=Path(__file__).resolve().parent
LAB=HOME.parents[1]


def jsonfile(rel):
    return json.loads((HOME/rel).read_bytes())


def pins():
    for root,source in ((HOME,"Pins.json"), (LAB,"Freeze.json")):
        for rel,pin in jsonfile(source).items():
            path=(root/rel).resolve()
            assert path.is_relative_to(root)
            assert hashlib.sha256(path.read_bytes()).hexdigest()==pin,rel
    owners=jsonfile("Owners.json")
    assert [r["id"] for r in owners]==["robustness","peer_drop","critic"]
    assert all((HOME/r["file"]).is_file() for r in owners)
    for md in HOME.rglob("*.md"):
        for link in re.findall(r"\]\(([^)]+)\)",md.read_text(encoding="utf-8")):
            p=(md.parent/link).resolve()
            assert p.is_relative_to(LAB) and p.is_file(),link


def validate_summary(independent):
    summary=jsonfile("Summary.json")
    details=jsonfile("Periods.json")
    assert not summary["unresolved"] and summary["small"]["orders"]==0
    assert jsonfile("Holds.json")==dict(account_holds={},small_unfunded_paths=28)
    rows={(r["span"],r["policy"],r["cost"]):r for r in summary["accounts"]}
    assert len(rows)==len(summary["accounts"])==len(details)==44
    assert sum(r["basis"]=="reused_pip254" for r in rows.values())==16
    for key,row in rows.items():
        times=details["/".join(key)]
        assert not row["first12_hit"] and not row["hit_average"]
        assert D(row["withdrawals_usd"])==0
        assert D(row["end_usd"])-40000==D(row["net_usd"])
        assert abs(D(row["monthly_net_usd"])-D(row["net_usd"])/row["months"])<D(".006")
        assert abs(D(row["first12_net_usd"])+D(times["later"]["gain_usd"])-D(row["net_usd"]))<=D(".01")
        assert sum(a["months"] for a in times["years"])==row["months"]
        assert sum(a["loss_months"] for a in times["years"])==row["loss_months"]
        assert sum(a["at_least_4000"] for a in times["years"])==row["at_least_4000"]
        assert all(t["months"]==12 for t in times["years"][:-1])
        assert times["years"][-1]["months"]==6 and times["years"][-1]["end_value_usd"]==row["end_usd"]
        assert abs(sum(map(D,times["realized_by_asset"].values()))-D(row["net_usd"]))<=D(".02")
    assert len(summary["comparisons"])==4
    for line in summary["comparisons"]:
        span,cost=line["span"],line["cost"]
        audit=independent["leaders"][span+"|"+cost]
        assert line["best_asset"]==audit["winner"]=="QQQ"
        assert line["best_asset_contribution_usd"]==audit["net"]
        assert rows[span,"Rotate",cost]["end_usd"]==audit["end"]
        assert details[span+"/Rotate/"+cost]["after_best_removed_net"]==audit["net_less_best"]
        assert line["excluded_end_usd"]==audit["omitted_end"]
        assert not line["excluded_beats_split"] and not line["excluded_beats_mix"]
        assert (D(line["rotate_less_split_usd"])>0)==(span=="Long" and cost=="Base")
    assert max(D(r["monthly_net_usd"]) for r in rows.values())==D("1974.25")
    return len(rows)


def main():
    if not (__debug__ and sys.dont_write_bytecode and sys.flags.isolated and sys.flags.no_site):
        raise RuntimeError("use Python 3.12 -B -I -S")
    pins()
    sys.path.insert(0,str(HOME))
    from peer_drop import audit
    from critic import check
    import report
    dates=audit.run()
    proof=check.run()
    counters=proof["counts"]
    assert dates["audit"]["tickets"]==counters["orders"]==3960
    assert dates["audit"]["months"]==counters["months"]==1512
    assert dates["audit"]["paths"]==counters["accounts"]==28
    assert dates["audit"]["refused"]==counters["refused"]==0
    assert dates["controls"]==16 and dates["control_months"]==864
    for name,actual in report.artifacts().items():
        assert actual.encode("utf-8")==(HOME/name).read_bytes(),name
    total=validate_summary(proof)
    print(json.dumps(dict(status="verified",closed_cases=total,archived_accounts=dates["controls"],
                          archived_months=dates["control_months"],new_comparisons=counters),sort_keys=True))


if __name__=="__main__":
    main()
