"""Synthetic day-boundary, budget and metadata cases. Python 3.12 -B -I -S."""
from pathlib import Path
from runpy import run_path

module = run_path(str(Path(__file__).with_name("module.py")))
compare, clock = module["_compare"], module["CLOCK"][:4]
t0, t1, t2, t3 = clock


def sale(d, entry, exit, coin="BNB", debit=".55"):
    return dict(decision=d, symbol=coin, entry=entry, exit=exit, units=".5", buy="1.09", debit=debit)


def reviews(first, later=("BNB", "busy", "")):
    return {t0: ("", "blank", ""), t1: first, t2: later, t3: ("", "blank", "")}


prior = sale("2026-07-30T12:00Z", "2026-07-30T13:00Z", "2026-08-01T13:00Z")
current = sale(t1, "2026-08-01T07:00Z", "2026-08-02T07:00Z")
purchased = reviews(("BNB", "bought", "daily"))
busy = reviews(("BNB", "busy", ""))
comparison = compare("r43", busy, purchased, [prior], [current], clock)
assert comparison["first"] == comparison["first_buy_change"] == t1
assert comparison["later_agreements"] == 2 and comparison["different_reviews"] == 1
assert comparison["mechanism"] == "occupancy" and comparison["blockers"][0]["requires_extension"]
earlier = dict(prior, exit="2026-07-31T13:00Z")
budget = reviews(("BNB", "budget", ""), ("BNB", "budget", ""))
weekly = compare("r25", budget, purchased, [earlier], [current], clock)
assert weekly["mechanism"] == "budget" and weekly["different_reviews"] == 2
assert [b["reason"] for b in weekly["blockers"]] == ["budget", "budget", "occupancy"]
changed_source = reviews(("BNB", "bought", "archive"))
same = compare("daily", changed_source, purchased, [current], [current], clock)
assert same["used_only"] == 1 and same["first"] == same["first_buy_change"] == ""
assert same["agreements"] == 4 and same["later_agreements"] == 0
memory = compare("r31", reviews(("", "blank", ""), ("", "blank", "")), purchased, [], [current], clock)
assert memory["mechanism"] == "nomination_memory" and memory["first_reset_pick"] == "BNB"
resized = compare("daily", purchased, purchased, [current], [dict(current, debit=".56")], clock)
assert resized["mechanism"] == "purchase_terms" and resized["first_buy_change"] == t1
assert module["_blocker"]("r43", t1, busy[t1], [dict(prior, exit=t1)])["exit"] == t1
for args in [
        ("r43", busy, purchased, [], [current]),
        ("r25", budget, purchased, [dict(earlier, entry="2026-07-25T07:00Z")], [current]),
        ("daily", purchased, purchased, [], [current]),
        ("daily", {}, purchased, [], [current])]:
    try:
        compare(*args, clock)
    except ValueError:
        continue
    raise AssertionError("Invalid history admitted")
print("10 comparison checks and 4 rejection checks passed")
