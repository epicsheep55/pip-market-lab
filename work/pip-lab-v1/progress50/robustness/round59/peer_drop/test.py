"""Synthetic comparisons only. Python 3.12 -B -I -S."""
from datetime import datetime, timedelta
from decimal import Decimal as D
import json
from pathlib import Path
from runpy import run_path

analyze = run_path(str(Path(__file__).with_name("module.py")))["analyze"]
key = ("daily", "kucoin", "0")


def trade(time, symbol, cents, duration=24):
    instant = datetime.fromisoformat(time)
    def stamp(hours):
        return (instant + timedelta(hours=hours)).strftime("%Y-%m-%dT%H:00Z")
    value = D(cents) / 100
    return dict(decision=stamp(0), entry=stamp(1), exit=stamp(1 + duration), symbol=symbol,
                units="1", debit=".50", credit=str(D(".50") + value), net=str(value))


def compare(rows, retained, blocked):
    path = {"control": rows, "skip": retained, "blocked": blocked}
    return json.loads(json.dumps(analyze({key: rows}, {key: path})))["daily|kucoin|0"]


rows = [trade("2025-08-02", "XRP", 10), trade("2025-08-05", "BNB", 10),
        trade("2025-11-30T18", "ZEC", 20, 5), trade("2025-12-03", "BNB", 30),
        trade("2026-02-07", "BNB", 0), trade("2026-03-31T18", "BNB", -11, 5),
        trade("2026-04-04", "BNB", -5), trade("2026-05-08", "SOL", 12),
        trade("2026-08-04", "SOL", -7)]
blocked = {"B": "BNB", "C": "BNB", "D": "SOL"}
retained = rows[:3] + [rows[7]]
result = compare(rows, retained, blocked)
b, c, d, total = [result[label] for label in "BCDT"]
assert b["skipped_buys"] == 3 and b["skipped_sales"] == 2
assert b["removed_wins"] == 1 and b["removed_losses"] == 0 and D(b["net_change"]) == D("-.30")
assert c["skipped_buys"] == 1 and c["skipped_sales"] == c["removed_losses"] == 2
assert D(c["earlier_skip_net"]) == D("-.11") and D(c["loss_saved"]) == D(".16")
assert D(d["net_change"]) == D(".07") and d["removed_wins"] == 0
assert total["skipped_sales"] == total["skipped_buys"] == 5 and total["earlier_skip_net"] == "0"
assert D(total["loss_saved"]) == D(".23") and D(total["gain_forgone"]) == D(".30")
assert D(total["net_change"]) == D("-.07")
none = {"B": "", "C": "", "D": ""}
assert all(v["net_change"] == "0" for v in compare([], [], none).values())
loss = [trade("2025-08-02", "ETH", -1), trade("2025-12-02", "ETH", 0)]
assert compare(loss, loss, none)["B"]["skipped_buys"] == 0
commit = [rows[1], trade("2025-11-30T23", "BNB", -2)]
assert compare(commit, commit, dict(none, B="BNB"))["B"]["skipped_sales"] == 0
for kept, mask in [(retained[1:], blocked), (retained + [rows[-1]], blocked),
                   ([dict(rows[0], units="2")] + retained[1:], blocked),
                   (retained, dict(blocked, C="ZEC")), (retained, dict(blocked, B="ZEC"))]:
    try:
        compare(rows, kept, mask)
    except ValueError:
        continue
    raise AssertionError("Incorrect mask or modified lot accepted")
print("11 comparison checks and 5 rejection checks passed")
