from collections import defaultdict
import csv
from decimal import Decimal as D
from hashlib import sha256
import json
from pathlib import Path
import runpy


HERE = Path(__file__).resolve().parent
module = runpy.run_path(str(HERE / "module.py"))
panel = ("full", "kucoin")


def sale(micro, delta, symbol="SOL", units="1"):
    debit = D(".5") + D(micro) / 1_000_000
    return dict(window="full", feed="kucoin", micro=micro, entry="2025-08-01T01:00Z",
                decision="2025-08-01T00:00Z", exit="2025-08-02T01:00Z", symbol=symbol,
                reason="time", units=units, buy=".49", sell=".51", cap=".62",
                net=delta, debit=str(debit), credit=str(debit + D(delta)), settled=str(8 + D(delta)))


def synthetic():
    compare = module["compare"]
    a = sale("0", ".0004")
    b = sale("200", "0")
    tie = compare([a], [b], panel)
    assert tie["lost_win"] == 1 and tie["win_both"] == 0 and tie["strongest_extra"]["gain"] == "0"
    gained = compare([sale("0", "0")], [sale("200", ".01", units=".9")], panel)
    assert gained["gained_win"] == 1 and gained["sign_flips"][0]["terms"] == "resized"
    unmatched = compare([a], [dict(b, symbol="BTC")], panel)
    assert unmatched["same_entries"] == 0 and unmatched["base_only_wins"] == 1 and unmatched["lost_win"] == 0
    mixed = compare([a], [dict(b, exit="2025-08-01T04:00Z", reason="stop", cap=".6")], panel)
    assert mixed["same_exits"] == 0 and mixed["same_cap"] == 0
    assert D(mixed["changes"]["other_terms"]) == D("-.0004")
    for bad in ([dict(b, settled="8.1")], [dict(b, credit="0")], [b, b], [sale("200", ".002")]):
        try:
            compare([a], bad, panel)
        except ValueError:
            continue
        raise AssertionError("malformed payment ledger accepted")
    print("Four synthetic comparisons and four malformed ledgers verified")


def archive():
    source = HERE.parents[2] / "ideas/round47"
    release = (source / "Release.json").read_bytes()
    assert sha256(release).hexdigest() == "c9aba6a3dd7dea572ecf8a7a1dc23b653e9b9a3c1a2cac6c71ea2675ed16327c"
    files = json.loads(release)["files"]
    assert sha256((source / "Agreement.json").read_bytes()).hexdigest() == files["Agreement.json"] == (
        "2d4a0f1640f1e20450995b5c423f919cd792a0733dcecf03f966018073e6ec0a")
    raw = (source / "Sales.csv").read_bytes()
    assert sha256(raw).hexdigest() == files["Sales.csv"]
    cases = defaultdict(list)
    for r in csv.DictReader(raw.decode().splitlines()):
        cases[r["window"], r["feed"], r["micro"]].append(r)
    results = module["analyze"](cases)
    json.dumps(results, allow_nan=False)
    for name, item in results.items():
        k = tuple(name.split("|"))
        base, extra = cases[k + ("0",)], cases[k + ("200",)]
        assert item["same_entries"] == item["same_exits"] == item["same_cap"] == len(base) == len(extra)
        assert D(item["net_change"]) == D(extra[-1]["settled"]) - D(base[-1]["settled"])
        print(name, item)


if __name__ == "__main__":
    synthetic()
    archive()
