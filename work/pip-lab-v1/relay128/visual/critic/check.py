"""Read-only PIP-445 challenge. Rebuild 72h cash and overlaps from the sale ledger."""
from csv import DictReader
from decimal import Decimal as D
from pathlib import Path
from collections import Counter
from sys import version_info

def read(path):
    with path.open(encoding="utf-8-sig", newline="") as fp:
        return list(DictReader(fp))

def check():
    root = Path(__file__).resolve().parents[3] / "progress50"
    rows = read(root / "ideas/round61/Durations.csv")
    ledger = read(root / "evidence/round61/Ledger.csv")
    cases = {(r["window"],r["feed"],int(r["micro"]),int(r["hours"])):r for r in rows}
    assert len(cases) == len(rows) == 24 and len(ledger) == 420
    assert sum(int(r["passed"]) for r in rows if r["window"] == "full") == 0
    assert sum(int(r["passed"]) for r in rows if r["window"] == "restart") == 8
    matches = 0
    for feed, n, m, expected in [("kucoin",91,14,("10.206966570476","10.159426496601")),
                                  ("binance",89,16,("9.191668790132","9.158821585242"))]:
        for i, fee in enumerate((0,200)):
            case = cases["full",feed,fee,72]
            mid = cases["full",feed,fee,48]
            one = cases["full",feed,fee,24]
            def subset(window):
                return [s for s in ledger if s["window"] == window and s["feed"] == feed and int(s["micro"]) == fee]
            full, restart = subset("full"), subset("restart")
            assert len(full) == int(case["sales"]) == n < 100 and len(restart) == m and n + m == 105
            def ids(sales):
                return Counter(tuple(s[k] for k in ("decision","entry","exit","symbol","reason","units","buy","sell","debit","credit")) for s in sales)
            assert not (ids(restart) - ids(full))
            matches += m
            for subset_rows, run in ((full,case),(restart,cases["restart",feed,fee,72])):
                cash = D(8)
                coins = Counter()
                for s in subset_rows:
                    pnl = D(s["credit"]) - D(s["debit"])
                    assert pnl == D(s["net"])
                    coins[s["symbol"]] += pnl
                    cash += pnl
                    assert cash == D(s["settled"])
                assert cash == D(run["cash"])
                assert cash - max(coins.values()) == D(run["no_asset"])
                assert cash - coins["ZEC"] == D(run["no_zec"])
                assert (cash > 8) == (feed == "kucoin" or run is case)
            assert D(case["cash"]) == D(expected[i])
            assert (D(case["cash"]) > D(mid["cash"])) == (feed == "kucoin")
            assert (D(case["no_zec"]) > 8) == (feed == "kucoin")
            assert D(mid["no_zec"]) < 8 < D(mid["no_best"]) and int(mid["sales"]) >= 100
            assert D(one["cash"]) < D(one["daily"])
            assert D(cases["restart",feed,fee,24]["no_best"]) < 8
            print(feed,fee,"72h minus 48h",D(case["cash"])-D(mid["cash"]),"ZEC share %",round(100*D(case["zec_net"])/D(case["net"]),2))
    assert matches == 60
    print("Verified 420 sale rows, 60 repeats and 24 duration cases on Python",version_info[:3])

if __name__ == "__main__":
    check()
