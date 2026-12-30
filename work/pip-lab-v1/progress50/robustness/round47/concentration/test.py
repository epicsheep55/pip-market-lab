import json
import runpy
from decimal import Decimal as D
from pathlib import Path

api = runpy.run_path(str(Path(__file__).with_name("module.py")))
analyze = api["analyze"]


def sale(day, symbol, amount, hour="00"):
    return dict(exit=f"{day}T{hour}:00Z", symbol=symbol, net=amount,
                debit=".6", credit=str(D(".6") + D(amount)))


def inputs(full, restart):
    cases = {(r, w, f, m): [] for r, f, m in api["GROUPS"] for w in ("full", "restart")}
    cases["daily", "full", "kucoin", "0"] = full
    cases["daily", "restart", "kucoin", "0"] = restart
    return cases


def check(full, restart=()):
    output = json.loads(json.dumps(analyze(inputs(full, restart))))
    assert len(output) == 36 and output["r43|binance|200"]["top"] == ""
    return output["daily|kucoin|0"]


history = [
    sale("2025-08-02", "ZEC", ".30"),
    sale("2025-11-28", "SOL", "-.20"),
    sale("2025-12-01", "ZEC", "-.20"),
    sale("2026-03-25", "SOL", ".10"),
    sale("2026-04-01", "ZEC", ".35"),
    sale("2026-07-20", "SOL", ".10"),
    sale("2026-08-01", "ETH", ".30"),
    sale("2026-11-30", "ZEC", "-.10", "23"),
]
history[2]["entry"] = "2025-11-30T00:00Z"
reset = [sale("2026-08-02", "ETH", ".50"), sale("2026-10-10", "ZEC", "-.05")]
result = check(history, reset)
assert result["top"] == "ZEC" and D(result["amount"]) == D(".35")
assert D(result["net"]) == D(".65") and D(result["no_coin"]) == D(".30")
assert [result[k] for k in ("positive_blocks", "top_positive_blocks", "no_coin_positive_blocks",
                            "surviving_blocks", "lost_blocks", "gained_blocks")] == [3,2,3,2,1,1]
blocks = result["blocks"]
assert [D(blocks[b]["no_coin"]) for b in "ABCDR"] == [D(x) for x in ("-.20",".10",".10",".30",".50")]
assert all(blocks[b]["top_n"] == 1 for b in "ABCDR")
assert D(blocks["B"]["top_net"]) == D("-.20") and D(blocks["R"]["top_net"]) == D("-.05")

tie = check([sale("2025-10-01","ZEC",".2"), sale("2025-10-03","BTC",".2")])
assert tie["top"] == "BTC" and tie["blocks"]["B"]["n"] == 0
absent = check([sale("2026-01-02","BTC","0"), sale("2026-02-02","SOL","-.1")], reset)
assert absent["top"] == "" and absent["amount"] == "0" and absent["positive_blocks"] == 0
assert absent["blocks"]["R"]["top_n"] == 0 and D(absent["blocks"]["R"]["no_coin"]) == D(".45")
one = check([sale("2026-09-01","SOL",".000000000001")], reset)
assert one["top"] == "SOL" and one["blocks"]["R"]["top_n"] == 0 and one["lost_blocks"] == 1
zero = check([])
assert zero["top"] == "" and zero["no_coin_positive_blocks"] == 0 and zero["surviving_blocks"] == 0
same_day = check([sale("2026-01-02","SOL",".15"), sale("2026-01-02","SOL","-.1","13")])
assert same_day["blocks"]["B"]["top_days"] == 1 and same_day["blocks"]["B"]["top_n"] == 2
bad = [inputs([dict(history[0], **change)], []) for change in (
    {"exit":"2025-07-31T23:00Z"}, {"exit":"2026-12-01T00:00Z"}, {"exit":"2026-11-31T00:00Z"},
    {"net":"-1"}, {"credit":"NaN"}, {"symbol":""})]
bad += [inputs([], [history[0]]), inputs([history[0], history[0]], []), {}]
for cases in bad:
    try:
        analyze(cases)
    except ValueError:
        continue
    raise AssertionError("Invalid ledger accepted")
print(f"{len(bad)+6} synthetic scenarios passed")
