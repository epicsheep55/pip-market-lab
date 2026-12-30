"""Synthetic binary masks, ties, abstentions and switches. No nominee files."""
from pathlib import Path
from runpy import run_path


api = run_path(str(Path(__file__).with_name("logic.py")))
coins = api["COINS"]


def example(prior, current, daily="5"):
    a = {s: str(prior.get(s, 0)) for s in coins}
    b = {s: current.get(s, "000000") for s in coins}
    for table, score in ((a, int), (b, lambda bits: bits.count("1"))):
        values = sorted(((score(table[s]), s) for s in coins), reverse=True)
        top = values[0][0]
        ties = sum(v == top for v, s in values)
        win = values[0][1] if top > 0 and ties == 1 and int(daily) >= 4 else ""
        table.update(maximum=str(top), ties=str(ties), winner=win, rising=daily)
    a["down_hours"] = "8"
    return api["compare"](a, b)


if __name__ == "__main__":
    rows = [example({"BTC": 1}, {"BTC":"001010"}, "4"),
            example({"ETH": 2}, {"BNB":"111111","BTC":"001101"}),
            example({"BTC": 2,"ETH": 2}, {"SOL":"000001"}),
            example({"BTC": 1}, {"SOL":"001000","BTC":"100000"}),
            example({}, {}), example({"BTC": 2}, {"SOL":"111100"}, "3")]
    total, dist = api["summarize"]({}, rows)
    assert [r["transition"] for r in rows] == ["retained", "switch", "added", "dropped", "both_blank", "both_blank"]
    assert rows[0]["BTC"] == 2 and rows[1]["maximum"] == 6
    assert rows[4]["ties"] == 7 and rows[5]["maximum"] == 4
    assert total["daily_pass"] == 5 and total["zero_max"] == total["positive_ties"] == 1
    assert sum(r["all_coin_cells"] for r in dist) == 42
    assert sum(r["passed_coin_cells"] for r in dist) == 35
    assert [r["nominations"] for r in dist] == [0, 1, 1, 0, 0, 0, 1]
    assert total["raw_picks"] == total["new_picks"] == 3
    for malformed in ("00101", "00101T", "1111111"):
        try:
            example({}, {"ZEC":malformed})
        except ValueError:
            continue
        raise AssertionError("invalid mask")
    print("8 synthetic count checks and 3 invalid masks passed")
