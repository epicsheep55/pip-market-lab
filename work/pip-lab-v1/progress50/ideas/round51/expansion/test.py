"""Invented event sequences. No source ledgers, price data or model evaluations."""
from decimal import Decimal as D
from pathlib import Path
from runpy import run_path


api = run_path(str(Path(__file__).with_name("audit.py")))
start = api["utc"]("2026-08-01T00:00Z")
identity = dict(window="restart", feed="fixture", micro="0")
coins = ["BTC", "SOL", "ZEC", "XRP", "TAO", "ETH"]


def time(n):
    return start+n*api["H"]


def text(n):
    return api["stamp"](time(n))


def make(side, states, exits, problem=""):
    reviews = [dict(decision=text(6*i), symbol=coins[i] if state != "blank" else "", status=state)
               for i, state in enumerate(states)]
    sales = []
    for n, (d, exit_time, kind) in enumerate(exits, 1):
        sales.append(dict(decision=text(d), symbol=coins[d//6], entry=text(d+side), exit=text(exit_time),
                          reason=kind, cap="0.62", debit="0.60", credit="0.55", net="-0.05",
                          settled=str(D(8)-D("0.05")*n)))
    account = dict(sales=len(sales), cash=str(D(8)-D("0.05")*len(sales)), missing=int(problem=="missing"),
                   unresolved=int(problem=="unresolved"), refused_close=states.count("close"),
                   refused_open=states.count("open"))
    return api["trace"](reviews, sales, account, side, time(54))


if __name__ == "__main__":
    a = make(1, ["bought","busy","bought","busy","close","late"], [(0,6,"stop"),(12,18,"stop")])
    b = make(2, ["open","bought","busy","bought","busy","late"], [(6,12,"stop"),(18,24,"stop")])
    result, grid, rows, coins_out = api["compare"](identity, a, b)
    assert result["changed"] == 5 and result["lost"] == result["gained"] == 2
    assert result["lost_direct"] == 1 and result["lost_cascade"] == 1 and result["gained_cascade"] == 2
    assert result["status_only_cascade"] == 1 and result["occupancy_changed"] == 4
    assert len(grid) == 36 and sum(r["reviews"] for r in grid) == 6
    assert [r["depth"] for r in rows] == [0,1,2,3,4] and all(r["root_decision"] == text(0) for r in rows)
    assert all(sorted(r) == sorted(api["DIFF"]) for r in rows)
    assert rows[1]["original_free"] == D("7.40") and rows[2]["original_free"] == D("7.95")
    assert rows[1]["original_exit"] == text(6) and rows[1]["cause"] == "one_sided_holding"
    assert len(coins_out) == 7 and sum(r["lost"] for r in coins_out) == 2
    c = make(1, ["bought", "bought"], [(0,5,"stop"),(6,31,"time")])
    d = make(2, ["bought", "busy"], [(0,6,"stop")])
    changed, _, displacement, _ = api["compare"](identity, c, d)
    assert changed["lost_shared_exit"] == 1 and displacement[0]["cause"] == "shared_stop"
    assert displacement[0]["earlier_release_of_shared"] == text(5) and displacement[0]["delayed_exit"] == text(6)
    diagonal = ["bought","busy","blank","busy","busy","late"]
    e = make(1, diagonal, [(0,25,"time")])
    f = make(2, diagonal, [(0,26,"time")])
    identical, matrix, events, _ = api["compare"](identity, e, f)
    assert identical["changed"] == 0 and not events and identical["unchanged"] == 6
    assert all(not t["reviews"] for t in matrix if t["original"] != t["delayed"])
    assert set(api["clocks"]("restart")).issubset(api["clocks"]("full"))
    for states, lots, problem in ((["open"], [], "missing"), (["close"], [], "unresolved"),
                                  (["bought","open"], [(0,6,"stop")], ""),
                                  (["bought"], [(0,25,"time")], ""), (["busy"], [], ""),
                                  (["late"], [], ""), (["bought"], [], "")):
        try:
            make(2, states, lots, problem)
        except ValueError:
            continue
        raise AssertionError("invalid sequence accepted")
    print("14 synthetic checks and 7 invalid cases passed")
