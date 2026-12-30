"""Synthetic guard counts and review transitions only."""
from itertools import product
from pathlib import Path
from runpy import run_path


logic = run_path(str(Path(__file__).with_name("logic.py")))
veto = run_path(str(Path(__file__).with_name("veto.py")))


def expect_failure(func, *args):
    try:
        func(*args)
    except ValueError:
        return
    raise AssertionError("invalid data accepted")


def example(base, extra):
    raw = "" if base == "blank" else "SOL"
    new = raw if base == extra == "pass" else ""
    row = dict(candidate=raw, winner=new, base=base, extra=extra)
    return logic["compare"](row, raw, new)


if __name__ == "__main__":
    rows = [example(a, b) for a, b in product(logic["STATES"], repeat=2)]
    rows.append(example("blank", "blank"))
    r = logic["summarize"]({}, rows)
    assert r["reviews"] == 17 and r["raw_picks"] == 16 and r["both_blank"] == 1
    assert r["both_failed"] == 9 and r["new_picks"] == 1 and r["dropped"] == 15
    assert r["removed_vs_base_pass"] == r["removed_vs_extra_pass"] == 3
    assert all(r[f"{k}_{s}"] == 4 for k in ("base","extra") for s in logic["STATES"])
    assert all(r[f"base_{a}_extra_{b}"] == 1 for a, b in product(logic["STATES"], repeat=2))
    assert logic["summarize"]({}, [rows[-1]])["dropped"] == 0
    expect_failure(example, "blank", "pass")
    expect_failure(example, "pass", "unknown")
    expect_failure(logic["compare"], dict(candidate="BTC", winner="XRP", base="pass", extra="pass"), "BTC", "XRP")
    expect_failure(logic["compare"], dict(candidate="SOL", winner="SOL", base="pass", extra="buy"), "SOL", "SOL")
    expect_failure(logic["compare"], dict(candidate="ETH", winner="", base="pass", extra="pass"), "ETH", "")
    pairs = [("buy","buy","bought","blank"), ("pass","nonpositive","busy","blank"),
             ("nonpositive","pass","close","blank"), ("pass","pass","busy","bought"),
             ("pass","pass","bought","busy"), ("pass","pass","bought","bought"),
             ("pass","pass","open","open"), ("pass","pass","late","late"),
             ("blank","blank","blank","blank")]
    changes, left, right = [], [], []
    for i, (a, b, s, t) in enumerate(pairs):
        row = dict(example(a,b), decision=str(i))
        changes.append(row)
        left.append(dict(decision=str(i), symbol=row["raw"], status=s))
        right.append(dict(decision=str(i), symbol=row["new"], status=t))
    actual = veto["partition"](left, right, changes)
    assert set(actual) == set(pairs) and sum(actual.values()) == len(pairs)
    expected = dict(both_funded=1, funded_old_only_changed=1, funded_new_only_changed=0,
                    new_only_former_busy=1, old_only_now_busy=1)
    for name, pool in (("old",left),("new",right)):
        for status in ("blank", "busy", "late", "close", "open", "bought"):
            expected[f"{name}_{status}"] = sum(i["status"] == status for i in pool)
    veto["verify_counts"](actual, expected)
    expect_failure(veto["verify_counts"], actual, dict(expected, new_busy=9))
    expect_failure(veto["partition"], left, right[:-1], changes)
    expect_failure(veto["partition"], left, [dict(right[0],status="busy"), *right[1:]], changes)
    print("16 joint guard states, original blanks, 9 transition rows, 8 invalid cases checked")
