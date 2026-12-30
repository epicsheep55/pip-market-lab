"""LM-US-02 follow-up on the original fixed histories. No network or real transactions."""
import csv
import json
import statistics
import sys
from pathlib import Path

D = Path(__file__).resolve().parent
P = D.parent
sys.path.insert(0, str(P))
import model as m
from run import as_csv, dump, same_or_new, stamp

RULES = ("Gain", "160000", "480000", "960000", "1200000", "1600000")
OPTIONS = ("Equity", "Reserve", "Balanced", "NoEquity")


def signal(yields, cut, trigger):
    mark = m.FLOOR * (1-cut)
    last = m.FLOOR
    for i,f in enumerate(yields, 1):
        mark *= f
        if (mark-last >= m.PAY - m.EPS) if trigger == "Gain" else (mark >= int(trigger)-m.EPS):
            return i, mark
        last = mark
    return None, None


def test_signals():
    assert signal([1.]*50, 0., "Gain") == (None, None)
    assert signal([2.2], .002, "Gain") == (None, None)
    assert signal([1.]*49+[4.], 0., "160000") == (50, 160_000)
    assert signal([4., .1, 10.], 0., "160000") == (1, 160_000)
    assert signal([1., 3., .1, 15.], 0., "Gain") == (2, 120_000)
    assert signal([.9, 2., 1.5], 0., "Gain") == (None, None)


def run(data):
    with (P/"Cohorts.csv").open("r") as fp:
        calendar = {(r["strategy"], r["cost"], int(r["start"])): r for r in csv.DictReader(fp)
                    if r["growth"]=="50" and not r["removed"]}
    details, summary = [], []
    for name in OPTIONS:
        for cost in m.STRATA:
            for trigger in RULES:
                rows = []
                for y in range(m.FIRST, m.COMMON_LAST+1):
                    ref = calendar[name, cost, y]
                    wait, opening = signal((m.net(data[z], name, cost, False) for z in range(y, y+50)),
                                           m.haircut(name, cost), trigger)
                    payment_start = y + wait if wait else None
                    result = dict(strategy=name,cost=cost,start=y,signal=trigger,wait=wait,
                                  first_spend=payment_start,opening=opening,
                                  full=0,paid=0,end=None,floor_kept=0,capital_kept=0,every_year=0)
                    if wait:
                        assert y < payment_start <= y + 50 and payment_start + 19 <= m.LAST
                        factors = [m.net(data[z], name, cost, True) for z in range(payment_start, payment_start+20)]
                        pay = m.payout(opening, factors)
                        result.update({k: pay[k] for k in ("full","paid","end","floor_kept","capital_kept","every_year")})
                        if wait == 50:
                            assert abs(float(ref["growth_end"]) - opening) < m.EPS
                            assert abs(float(ref["end"]) - result["end"]) < m.EPS
                            assert int(ref["full"]) == result["full"]
                    if trigger == "Gain":
                        assert str(wait or "") == ref["first_gain"]
                    if trigger == "160000":
                        assert str(wait or "") == ref["first_160k"]
                    result["calendar_paid"] = int(ref["full"] == "20")
                    result["calendar_kept"] = int(ref["capital_kept"])
                    rows.append(result)
                details.extend(rows)
                activated = [r for r in rows if r["wait"]]
                protected = [r for r in rows if r["capital_kept"]]
                def middle(group):
                    return statistics.median(r["wait"] for r in group) if group else None
                roll = dict(strategy=name,cost=cost,signal=trigger,starts=len(rows),
                            activated=len(activated),untriggered=len(rows)-len(activated),
                            median_wait_if_triggered=middle(activated),
                            all_paid=sum(r["full"] == 20 for r in rows),
                            floor_kept=sum(r["floor_kept"] for r in rows),
                            capital_kept=len(protected),every_year=sum(r["every_year"] for r in rows),
                            median_wait_if_capital_kept=middle(protected),
                            earliest_wait_if_capital_kept=min((r["wait"] for r in protected),default=None),
                            latest_wait_if_capital_kept=max((r["wait"] for r in protected),default=None))
                for name_case, outcome in (("paid","calendar_paid"),("kept","calendar_kept")):
                    for a,b,label in ((1,1,"both"),(1,0,"signal_only"),(0,1,"calendar_only"),(0,0,"neither")):
                        roll[name_case+"_"+label] = sum(
                            (r["capital_kept"] if name_case=="kept" else int(r["full"]==20))==a and r[outcome]==b
                            for r in rows
                        )
                    assert sum(roll[name_case+"_"+z] for z in ("both","signal_only","calendar_only","neither")) == len(rows)
                summary.append(roll)
    assert len(details)==1296 and len(summary)==48
    return {"Signals.csv":as_csv(details), "Summary.csv":as_csv(summary)}


if __name__=="__main__":
    assert sys.version_info[:2] == (3,12)
    test_signals()
    assert m.sha(P/"Lock.json") == json.loads((P/"Receipt.json").read_bytes())["lock_sha256"]
    assert m.sha(P/"Cohorts.csv") == json.loads((P/"Receipt.json").read_bytes())["outputs"]["Cohorts.csv"]
    assert all(m.sha(P/k) == v for k,v in json.loads((P/"Lock.json").read_bytes())["inputs"].items())
    source = {k:m.sha(P/k) for k in (
        "trigger/Plan.md","trigger/run_signals.py","model.py","run.py","Lock.json","Receipt.json"
    )}
    if sys.argv[1:] == ["--seal"]:
        assert not (D/"Lock.json").exists()
        same_or_new("trigger/Lock.json", dump(dict(time_utc=stamp(),inputs=source)))
        print("Locked",m.sha(D/"Lock.json"))
    else:
        assert not sys.argv[1:]
        assert source == json.loads((D/"Lock.json").read_bytes())["inputs"]
        for k,b in run(m.table()[0]).items():
            same_or_new("trigger/"+k,b)
        hashes = {k:m.sha(D/k) for k in ("Signals.csv","Summary.csv","Lock.json")}
        if (D/"Receipt.json").exists():
            assert hashes == json.loads((D/"Receipt.json").read_bytes())["hashes"]
        else:
            same_or_new("trigger/Receipt.json", dump(dict(time_utc=stamp(),hashes=hashes)))
        print("Reconciled 1296 signal attempts against the 50-year comparison")
