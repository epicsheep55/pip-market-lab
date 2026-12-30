"""Synthetic PIP-426 stops, time exits, horizon, cash and displacement tests."""
from decimal import Decimal as D
from pathlib import Path
from runpy import run_path


api = run_path(str(Path(__file__).with_name("audit.py")))
start = api["utc"]("2026-08-01T00:00Z")
identity = dict(window="restart", feed="fixture", micro="0")


def time(h):
    return start + h*api["H"]


def text(h):
    return api["stamp"](time(h))


def make(hold, states, lots, end=204, *, micro="0", missing=0, unresolved=0, debit="0", entry=1):
    reviews = []
    for i, state in enumerate(states):
        asset = api["COINS"][i%7] if state != "blank" else ""
        reviews.append(dict(decision=text(6*i), symbol=asset, status=state))
    sales = []
    fee = D(micro)/1_000_000
    cash = D(8)
    for d, sold, kind in lots:
        price = D(".60")
        sell = D(".51") if kind == "stop" else D(".61")
        paid = price * D("1.001") + fee
        received = sell * D(".999") - fee
        cash += received-paid
        sales.append(dict(decision=text(d), symbol=reviews[d//6]["symbol"], entry=text(d+entry),
                          exit=text(sold), reason=kind, cap=".62", units=1, buy=price, sell=sell,
                          debit=paid, credit=received, gross=sell-price, net=received-paid, settled=cash))
    gross = sum(r["gross"] for r in sales)
    account = dict(sales=len(lots), cash=cash, missing=missing, unresolved=unresolved, outstanding_debit=debit,
                   refused_close=states.count("close"), refused_open=states.count("open"),
                   stops=sum(t[2]=="stop" for t in lots), gross=gross, cost=gross-(cash-8))
    audit = api["trace"](reviews, sales, account, hold, time(end))
    metrics = api["exposure"](audit, account, micro, end)
    return audit, metrics


def reject(job):
    try:
        job()
    except ValueError:
        return
    raise AssertionError("invalid event accepted")


if __name__ == "__main__":
    old = ["busy"]*24
    new = ["busy"]*24
    for k in (0,5,10,15,22):
        old[k] = "bought"
    for k in (0,13,18):
        new[k] = "bought"
    old[3] = new[3] = "blank"
    old[20:22] = ["close", "open"]
    new[16:18] = ["close", "open"]
    new[19:] = ["close", "close", "open", "late", "late"]
    a, ma = make(24, old, [(0,25,"time"),(30,54,"stop"),(60,85,"time"),(90,115,"time"),(132,157,"time")])
    b, mb = make(72, new, [(0,73,"time"),(78,90,"stop"),(108,109,"stop")])
    summary, matrix, rows, coins = api["compare"](identity, a, b)
    metrics = api["turnover"](identity, (ma,mb), (a,b))
    assert summary["shared"] == 1 and summary["lost"] == 4 and summary["gained"] == 2
    assert summary["lost_direct"] == 1 and summary["lost_shared_exit"] == 2
    assert summary["lost_cascade"] == 1 and summary["gained_cascade"] == 2
    assert summary["max_depth"] == 4
    assert len(matrix) == 36 and sum(r["reviews"] for r in matrix) == 24 and len(coins) == 7
    assert all(set(r) == set(api["DIFF"]) for r in rows)
    keyed = {r["decision"]:r for r in rows}
    assert keyed[text(30)]["earlier_release_of_shared"] == text(25)
    assert keyed[text(30)]["delayed_free"] == D("7.3994")
    assert keyed[text(90)]["delayed_exit"] == text(90) and keyed[text(90)]["depth"] == 3
    assert keyed[text(108)]["root_decision"] == text(0)
    assert keyed[text(132)]["cause"] == "horizon" and keyed[text(138)]["root_decision"] == text(132)
    assert metrics["sales_change"] == -2 and metrics["debit_change"] == D("-1.2012")
    assert metrics["original_hours_low"] == 119 and metrics["original_hours_high"] == 120
    assert metrics["delayed_hours_low"] == 83 and metrics["delayed_hours_high"] == 85
    assert metrics["hours_change_low"] == -37 and metrics["hours_change_high"] == -34
    assert metrics["both_busy_different_purchase"] == 7
    assert metrics["cost_saving"] + metrics["gross_change"] == metrics["net_change"]
    c, mc = make(24, ["bought","busy","open"], [(0,6,"stop")], micro="200")
    d, md = make(72, ["bought","busy","open"], [(0,6,"stop")], micro="200")
    assert c[0][text(6)][2] == D("7.3992") and c[0][text(12)][2] == D("7.90849")
    assert mc == md and mc["hours_low"] == 5 and mc["hours_high"] == 6
    assert api["compare"](identity, c, d)[0]["changed"] == 0
    e, me = make(24, ["bought"], [(0,25,"time")], end=26)
    f, mf = make(72, ["bought"], [(0,73,"time")], end=74)
    assert api["turnover"](identity,(me,mf),(e,f))["hours_change_low"] == 48
    assert make(24, ["bought"], [(0,24,"stop")])[1]["hours_high"] == 24
    assert make(72, ["bought"], [(0,72,"stop")])[1]["hours_high"] == 72
    assert make(72, ["late"], [], end=73)[1]["hours_high"] == 0
    assert make(24, ["late"], [], end=25)[1]["sales"] == 0
    assert len(api["clocks"]("full")) == 1948 and len(api["clocks"]("restart")) == 488
    for bad in (lambda: make(72,["open"],[],missing=1),
                lambda: make(72,["open"],[],unresolved=1),
                lambda: make(72,["open"],[],debit=".60"),
                lambda: make(72,["busy"],[]),
                lambda: make(72,["bought"],[(0,73,"stop")]),
                lambda: make(72,["bought"],[(0,72,"time")]),
                lambda: make(72,["bought"],[(0,73,"time")],entry=2),
                lambda: make(72,["bought"],[(0,1,"stop")],end=73),
                lambda: make(72,["bought","close"],[(0,6,"stop")]),
                lambda: make(72,["bought"],[]),
                lambda: api["compare"](identity,make(24,["open"],[])[0],f),
                lambda: api["compare"](identity,make(24,["bought"],[(0,4,"stop")])[0], f)):
        reject(bad)
    print("26 synthetic checks and 12 invalid event sequences passed")
