import json
import runpy
from decimal import Decimal as D
from pathlib import Path

api = runpy.run_path(str(Path(__file__).with_name("module.py")))
analyze, keys = api["analyze"], api["CASES"]


def trade(day, symbol, amount, entry="2026-08-01T01:00Z"):
    return dict(entry=entry, exit=day+"T01:00Z", symbol=symbol, debit=".60",
                credit=str(D(".60") + D(amount)), net=amount)


def ledger(rows):
    return {k: rows for k in keys}


def report(rows):
    data = json.loads(json.dumps(analyze(ledger(rows))))
    assert len(data) == 64
    return data["daily|restart|kucoin|0"]


rows = [
    trade("2026-08-31", "ZEC", "-.25"),
    trade("2026-09-01", "ZEC", ".31", "2026-08-31T01:00Z"),
    trade("2026-09-04", "ZEC", "-.01"),
    trade("2026-09-09", "BTC", "-.10"),
    trade("2026-10-08", "ETH", ".20"),
    trade("2026-11-03", "ETH", ".05"),
]
r = report(rows)
assert r["best_month"] == "2026-09" and D(r["best_month_net"]) == D(".2")
assert r["month_top"] == "ZEC" and D(r["month_top_net"]) == D(".30")
assert r["account_top"] == "ETH" and D(r["account_top_net"]) == D(".25")
assert D(r["month_top_account_net"]) == D(".05") and D(r["account_top_month_net"]) == 0
assert D(r["zec"]) == D(".05") and D(r["other"]) == D(".15")
assert D(r["best_zec"]) == D(".3") and D(r["best_other"]) == D("-.1")
assert D(r["net_less_best_month"]) == 0 and D(r["net_less_month_top"]) == D("-.10")

r = report([trade("2026-09-01", "ZEC", ".10"), trade("2026-09-08", "BTC", ".10")])
assert r["month_top"] == r["account_top"] == "BTC"
r = report([trade("2026-08-02", "BTC", ".05"), trade("2026-08-03", "ZEC", "-.05")])
assert r["best_month"] == r["month_top"] == "" and r["month_top_net"] == "0"
assert r["best_zec"] == r["best_other"] == "0" and r["account_top"] == "BTC"
r = report([trade("2026-11-30", "ETH", "-.01")])
assert r["account_top"] == r["best_month"] == "" and D(r["net_less_best_month"]) == D("-.01")
r = report([])
assert r["best_month"] == r["month_top"] == r["account_top"] == "" and r["net"] == "0"
r = report([trade("2026-08-02", "SOL", ".000000000001")])
assert r["best_month"] == "2026-08" and r["month_top_net"] == "0.000000000001"
cases = ledger([])
cases["r41", "full", "binance", "200"] = [trade("2025-08-02", "ZEC", ".05", "2025-08-01T01:00Z")]
out = analyze(cases)
assert out["r41|full|binance|200"]["best_month"] == "2025-08"
assert sum(bool(r["best_month"]) for r in out.values()) == 1

for broken in ({"net":"1"}, {"credit":"NaN"}, {"exit":"2026-12-01T01:00Z"},
               {"exit":"2026-09-31T01:00Z"}, {"exit":"2026-09-01T01:59Z"}, {"symbol":""}):
    try:
        report([dict(rows[0], **broken)])
    except ValueError:
        continue
    raise AssertionError(broken)
try:
    analyze({})
except ValueError:
    pass
else:
    raise AssertionError("Missing cohorts accepted")
print("14 synthetic scenarios passed across all 64 supplied keys")
