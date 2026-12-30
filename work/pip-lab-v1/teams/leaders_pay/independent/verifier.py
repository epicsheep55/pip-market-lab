"""Supplementary comparisons of transaction sizing, settlement, failed path, and timing."""
from collections import Counter
from decimal import Decimal as D
from pathlib import Path
import json
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from history import ROOT, rows, sha, write
from compare import KEYS, THEIRS, FIELDS
from rebuild2 import Prices, replay


def index(data, names):
    table = {tuple(row[k] for k in names): row for row in data}
    assert len(table) == len(data)
    return table


def check_table(left, right, fields):
    assert set(left) == set(right)
    largest = Counter()
    for key in left:
        own, other = left[key], right[key]
        for a, b in fields.items():
            x, y = own[a], other[b]
            if a in {"signal", "settled", "sale_day", "last", "bill_date", "trigger", "month"}:
                assert x == y, (key,a,x,y)
            else:
                gap = abs(D(x)-D(y))
                limit = D("1e-8") if a in {"drawdown", "economic_dd", "units"} else D("1e-5")
                assert gap < limit, (key,a,x,y,gap)
                if a in {"paid", "paid_before", "buys", "sales", "active", "closures", "request", "closed"}:
                    assert not gap
                largest[a] = max(largest[a], gap)
    return dict(rows=len(left), fields=fields, comparisons=len(fields)*len(left),
        maxima={s:str(v) for s,v in largest.items()})


def verify():
    primary = json.loads((ROOT/"Primary.json").read_bytes())["outputs"]
    assert all(sha(ROOT/(k+".csv")) == v for k,v in primary.items())
    result = {}
    own = index(rows(ROOT/"Events.csv"), KEYS+["day", "ticker", "side"])
    lead = index(rows(THEIRS/"Orders.csv"), KEYS+["filled", "ticker", "side"])
    for r in own.values():
        assert r["signal"] < r["day"] <= r["settled"]
        if r["side"] == "sell":
            assert r["day"] < r["settled"]
        r["basis"] = (D(r["gross"])+D(r["fee"]) if r["side"]=="buy" else
                      D(r["gross"])-D(r["fee"])-D(r["realized"]))
    result["tickets"] = check_table(own, lead, dict(signal="planned", settled="settled", basis="basis",
        gross="gross", units="units", fee="fee", closed="closed", realized="realized"))
    own = index(rows(ROOT/"Months.csv"), KEYS+["month"])
    lead = index(rows(THEIRS/"Months.csv"), KEYS+["month"])
    for r in own.values():
        r["bill_date"] = r["due_date"] if r["active"]=="1" else ""
    result["daily_stats"] = check_table(own, lead, dict(bill_date="bill_date",
        low="daily_min", high="daily_max", positions="open_count", economic_dd="economic_dd",
        before_payment="prepay_net"))
    own = index(rows(ROOT/"Failed.csv"), KEYS)
    lead = index(rows(THEIRS/"Failures.csv"), KEYS)
    result["refusals"] = check_table(own, lead, dict(last="last_completed", opening="last_mark",
        sale_day="refusal", free_before="free", protected="protected", gross="gross",
        fees="charges", shortfall="cash_missing", paid_before="paid_before_stop", prior_months="completed_months"))
    px, prefix = Prices(), []
    for key in own:
        try:
            replay(px, *key)
        except AssertionError as exc:
            tb = exc.__traceback__.tb_next
            assert tb.tb_frame.f_code is replay.__code__
            context = tb.tb_frame.f_locals
            assert context["a"].available < D("-.000001")
            prefix.extend({**dict(zip(KEYS,key,strict=True)), **r} for r in context["history"])
        else:
            raise ValueError("no original refusal")
    result["before_refusal"] = check_table(index(prefix,KEYS+["month"]),
        index(rows(THEIRS/"BeforeFailure.csv"),KEYS+["month"]), {k:k for k in FIELDS["Months"]})
    result["lead_files"] = {f:sha(THEIRS/(f+".csv")) for f in
        ["Orders","Months","Failures","BeforeFailure"]}
    result["reviewer_files"] = {f:sha(ROOT/f) for f in ["Primary.json","Cohorts.json","Failed.csv",
        "verifier.py", "compare.py"]}
    print(write("Supplement.json", result))
    print(json.dumps(result, indent=2))


if __name__=="__main__":
    assert __debug__ and sys.version_info[:2]==(3,12)
    verify()
