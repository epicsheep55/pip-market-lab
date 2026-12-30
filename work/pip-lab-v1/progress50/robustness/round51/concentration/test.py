import json
import runpy
from decimal import Decimal as D
from itertools import combinations, product
from pathlib import Path


api = runpy.run_path(str(Path(__file__).with_name("module.py")))


def sale(day, amount, hour=1):
    return dict(entry=f"2026-08-{day:02d}T{hour:02d}:00Z", debit=".60",
                credit=str(D(".6") + D(amount)), net=amount)


def check(rows):
    cases = {k: [] for k in api["KEYS"]}
    cases["full", "kucoin", "0"] = rows
    out = json.loads(json.dumps(api["analyze"](cases)))
    assert len(out) == 8 and out["restart|kucoin|0"]["date_n"] == 0
    return out["full|kucoin|0"]


rows = [sale(1, ".40"), sale(1, "-.10", 19), sale(2, ".20"), sale(3, ".20"),
        sale(4, ".20"), sale(5, "-.20"), sale(6, ".01"), sale(6, "-.01", 19)]
rows[1]["exit"] = "2026-08-02T01:00Z"
expected = dict(k=3, before="0.20", after="0", tie_n=3, tie_used=2,
                dates=["2026-08-01", "2026-08-02", "2026-08-03"], date_n=6, positive_dates=4)
assert check(rows) == expected == check(rows[::-1])
negative = check([sale(1, ".1"), sale(2, "-.2")])
assert negative["before"] == negative["after"] and D(negative["after"]) == D("-.1")
assert negative["k"] == negative["tie_used"] == negative["tie_n"] == 0
assert negative["dates"] == [] and negative["positive_dates"] == 1
assert check([sale(1, ".1"), sale(2, "-.1")])["k"] == 0
assert check([]) == dict(k=0, before="0", after="0", tie_n=0, tie_used=0,
                         dates=[], date_n=0, positive_dates=0)
tiny = check([sale(1, ".1"), sale(2, ".000000000001")])
assert tiny["k"] == 2 and D(tiny["before"]) == D(".000000000001")
assert tiny["tie_used"] == tiny["tie_n"] == 1
for issue in (dict(credit="NaN"), dict(net=".2"), dict(entry="2026-12-01T01:00Z"),
              dict(entry="2026-02-29T01:00Z"), dict(entry="2026-08-01T01:01Z")):
    try:
        check([dict(rows[0], **issue)])
    except ValueError:
        continue
    raise AssertionError(issue)

# Independently enumerate all removed subsets for short signed histories.
tested = 0
for values in product(range(-2, 3), repeat=4):
    sample = [sale(i+1, str(D(v)/100)) for i, v in enumerate(values)]
    answer = api["cutoff"]("restart", sample)
    fewest = min(k for k in range(5) if any(
        sum(values[i] for i in range(4) if i not in removed) <= 0
        for removed in combinations(range(4), k)))
    assert answer["k"] == fewest
    assert D(answer["after"]) <= 0
    assert fewest == 0 or D(answer["before"]) > 0
    tested += 1
print(f"{tested} exhaustive four-date histories and 11 edge checks passed")
