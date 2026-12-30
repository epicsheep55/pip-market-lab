"""Synthetic calendars only. Python 3.12 -B -I -S."""
from decimal import Decimal as D
from itertools import product
from json import dumps
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from module import analyze


def run(a, b):
    def calendar(amounts):
        return [dict(entry=f"2026-08-{day:02}T{i:02}:00Z", exit="2026-09-01T00:00Z",
                     debit=".50", credit=str(D(".50") + D(v)), net=v)
                for i, (day, v) in enumerate(amounts)]

    cases = {key: calendar(a if key[1] == "binance" else b)
             for key in product(("full", "restart"), ("binance", "kucoin"), ("0", "200"))}
    out = analyze(cases)
    dumps(out, allow_nan=False)
    assert len(out) == 6
    for key, panel in out.items():
        for result in panel.values():
            if result["upper"] is None:
                assert result["dates"] == [] and "before" not in result and "after" not in result
                continue
            assert len(result["dates"]) == result["upper"]
            assert len(result["after"]) == (4 if key.endswith("all") else 2)
            assert all(D(v) <= 0 for v in result["after"].values())
            assert not result["upper"] or any(D(v) > 0 for v in result["before"].values())
    return out["full|0"]


tie = [(1, ".10"), (2, ".20"), (3, "-.21")]
t = run(tie, tie)
assert t["union"] == t["common"] and t["union"]["dates"] == ["2026-08-01"]
assert D(t["union"]["after"]["full|binance|0"]) == D("-.01")

separate = run([(1, ".02")], [(2, ".03")])
assert separate["union"]["upper"] == 2 and separate["common"]["upper"] is None
assert D(separate["union"]["before"]["full|kucoin|0"]) == D(".03")
assert run([], [])["common"]["upper"] == 0
assert run([(1, "-.01")], [(1, "0")])["union"]["upper"] == 0

# A loss on a selected day increases the other setting's surviving gain.
signed = run([(1, ".20"), (2, ".01"), (3, "-.11")], [(1, "-.03"), (2, ".04"), (3, ".06")])
assert signed["common"]["dates"] == ["2026-08-01", "2026-08-03", "2026-08-02"]
assert D(signed["common"]["before"]["full|kucoin|0"]) == D(".04")

# One date with two sales is ranked by its signed net, even if it loses.
daily = [(1, ".10"), (1, "-.12"), (2, ".05")]
assert run(daily, daily)["union"]["dates"] == ["2026-08-02"]
print("6 synthetic scenarios across 6 panels and both date universes passed")
