"""Synthetic transaction records only. No historical inputs."""
from decimal import Decimal as D
from pathlib import Path
from runpy import run_path


api = run_path(str(Path(__file__).with_name("turnover.py")))
hour, iso = api["H"], api["iso"]
origin = api["utc"]("2026-08-01T00:00Z")
case = ("restart", "fake", "200")


def make(spec):
    lots, renewals = [], []
    cash = D(8)
    for d, coin, life, requested in spec:
        when = origin + d * hour
        expiry = 49 if requested else 25
        reason = "time" if life == expiry else "stop"
        status = "extended" if requested else "stopped" if life < 24 else "different"
        cash -= D(".0014")
        lots.append(dict(decision=iso(when), symbol=coin, entry=iso(when + hour), exit=iso(when + life*hour),
                         units="1", buy=".50", sell=".50", debit=".5007", credit=".4993",
                         gross="0", net="-.0014", reason=reason, settled=str(cash)))
        renewals.append(dict(decision=iso(when), symbol=coin, review=iso(when + 24*hour),
                             fresh=coin if requested else "", status=status))
    account = dict(sales=len(lots), cash=str(cash), gross="0", cost=str(8-cash),
                   missing=0, unresolved=0, stops=sum(r["reason"] == "stop" for r in lots))
    return account, lots, renewals


def analyze(spec):
    account, lots, renewals = make(spec)
    return api["summarize"](case, account, api["join"](lots, renewals), True)


if __name__ == "__main__":
    baseline, daily = analyze([(0, "AAA", 25, False), (30, "AAA", 25, False),
                               (66, "AAA", 6, False), (78, "BBB", 1, False)])
    assert baseline["sales"] == 4 and baseline["transitions"] == 3
    assert baseline["same_name"] == 2 and baseline["first_clock"] == 2
    assert baseline["same_first"] == baseline["same_later"] == baseline["different_first"] == 1
    assert daily[1]["entry"] == origin + 31 * hour
    assert api["first_clock"](daily[2]["exit"]) == origin + 78 * hour
    assert (baseline["hours_low"], baseline["hours_high"]) == (53, 55)
    assert baseline["principal"] == D("2") and baseline["debit"] == D("2.0028")
    assert baseline["fixed"] == D(".0016") and baseline["costs"] == D(".0056")
    revised, longer = analyze([(0, "AAA", 49, True), (54, "AAA", 24, True)])
    assert revised["extensions"] == 2 and revised["stops"] == 1
    assert revised["assessments"] == 2 and revised["overridden_at_review"] == revised["deferred"] == 1
    interrupted, _ = analyze([(0, "AAA", 25, True)])
    assert interrupted["stop_in_first_extra_hour"] == interrupted["deferred"] == 1
    assert (revised["hours_low"], revised["hours_high"]) == (71, 72)
    changes = api["matched"]({}, daily, longer)
    assert len(changes) == 2 and changes[0]["same_first_still_held"] == 1 and not changes[1]["original_match"]
    _, stopped = analyze([(0, "AAA", 24, True)])
    short = api["matched"]({}, daily, stopped)[0]
    assert short["same_first"] and not short["still_held"]
    blank, _ = analyze([])
    assert blank["transitions"] == blank["first_clock"] == 0
    for invalid in ([(0, "AAA", 6, False), (6, "BBB", 25, False)],
                    [(0, "AAA", 23, True)], [(0, "AAA", 26, False)], [(2880, "AAA", 49, True)]):
        try:
            analyze(invalid)
        except ValueError:
            continue
        raise AssertionError("invalid synthetic transaction sequence accepted")
    print("15 synthetic checks and 4 invalid sequences passed")
