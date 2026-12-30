"""Synthetic integer comparisons. No market files."""
from pathlib import Path
from runpy import run_path


api = run_path(str(Path(__file__).with_name("logic.py")))
coins = api["COINS"]


def ranks(counts, old, new, down=6, rising=5):
    raw = dict(rising=str(rising), down_hours=str(down), maximum=str(old[0]), ties=str(old[1]), winner=old[2])
    revised = dict(rising=str(rising), maximum=new[0], ties=str(new[1]), winner=new[2])
    for s in coins:
        revised[s] = counts.get(s, "6/0/0")
        raw[s] = revised[s].split("/")[1]
    return raw, revised


def change(*args, **kwargs):
    return api["compare"](*ranks(*args, **kwargs))


if __name__ == "__main__":
    assert change({"BTC": "6/2/0"}, (2, 1, "BTC"), ("1/3", 1, "BTC"))["transition"] == "retained"
    switched = change({"BNB": "6/3/6", "BTC": "6/2/0"}, (3, 1, "BNB"), ("1/3", 1, "BTC"))
    assert switched["transition"] == "switch" and switched["reason"] == "lower_positive"
    assert change({"BNB": "6/2/6"}, (2, 1, "BNB"), ("0/1", 7, ""))["transition"] == "dropped_nonpositive"
    assert change({"ETH": "6/2/3", "BTC": "6/1/0"}, (2, 1, "ETH"), ("1/6", 2, ""))["transition"] == "dropped_tie"
    assert change({"ETH": "6/1/2", "BTC": "6/1/0"}, (1, 2, ""), ("1/6", 1, "BTC"))["transition"] == "added_from_tie"
    assert change({s: "0/0/0" for s in coins}, (0, 7, ""), ("", 0, ""), 0)["new_state"] == "excluded"
    assert change({"BTC": "24/3/0"}, (3, 1, "BTC"), ("0/1", 6, ""), 24)["w24"] == 1
    assert change({"BTC": "6/2/0"}, (2, 1, ""), ("1/3", 1, ""), rising=3)["new_state"] == "breadth"
    old, new = ranks({"BTC": "6/2/0"}, (2, 1, "BTC"), ("1/3", 1, "BTC"))
    old["BTC"] = "3"
    try:
        api["compare"](old, new)
    except ValueError:
        print("8 synthetic nomination checks and 1 invalid count check passed")
    else:
        raise AssertionError("mismatched numerator accepted")
