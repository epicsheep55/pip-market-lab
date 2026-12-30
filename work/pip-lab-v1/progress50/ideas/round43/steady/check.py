"""PIP-377 preflight. Read published methods and catalog metadata only."""
from decimal import Decimal
from hashlib import sha256
from itertools import product
import json
from pathlib import Path
import sys


assert sys.version_info[:2] == (3, 12) and sys.dont_write_bytecode and __debug__
assert sys.flags.isolated and sys.flags.no_site
here = Path(__file__).resolve().parent
root = here.parents[2]
pins = {}


def read(name, *checks):
    path = (root / name).resolve()
    assert path.is_relative_to(root.parent)
    assert path.suffix in (".md", ".py") or name == "lookup/Catalog.json"
    data = path.read_bytes()
    pins[name] = sha256(data).hexdigest()
    text = data.decode("utf-8")
    for phrase in checks:
        assert phrase in text, (name, phrase)
    return text


catalog = json.loads(read("lookup/Catalog.json"))
read("lookup/index.py", "exit_rule=='new'", "same dated picks only")
assert pins["lookup/index.py"] == catalog["checker"]
read("lookup/Plan.md", "The new category never returns a prior account.")
assert pins["lookup/Plan.md"] == catalog["protocol"]
assert len(catalog["registry"]) == 98
policies = ("daily", "continuation", "new")
counts = {name: sum(len(r[name]) for r in catalog["registry"]) for name in policies}
assert counts == catalog["accounts"] == {"daily": 244, "continuation": 40, "new": 0}
parent = [r for r in catalog["registry"] if r["period"] == "later" and r["label"] == "plurality"]
assert len(parent) == 1 and parent[0]["scope"] == "all"
assert all(parent[0][p][m] == folder + "/Accounts.csv"
           for p, folder in (("daily", "support"), ("continuation", "continuation"))
           for m in ("0", "200"))
assert not parent[0]["new"]

read("source/Plan.md", "August 1, 2025", "August 1, 2026", "November 30, 2026",
     "0 and 200 millionths", "no sale-hour reentry", "15% stop")
read("source/costs.py", "if d<=busy:status='busy'", "busy=v.epoch(rec[1])")
read("../teams/quantity_hold/Plan.md", "at or before the prior sale hour", "D+1 open")
read("continuation/Plan.md", "entry +24h", "S−1h", "S−2h", "another 24h")
read("continuation/day.py", "when=e+DAY", "while True:", "estimate<=last")
read("../teams/net_hold/Plan.md", "R or R−6 hours", "same up or down regime",
     "move the scheduled sale forward six hours", "E+72", "Maximum eight extensions")
read("../teams/hold_extension/Protocol.md", "96 hours after entry", "held name still ranks first")
read("../teams/extension_history/Protocol.md", "96-hour renewal is the sole treatment")
read("../teams/low_turnover/Protocol.md", "Each priced sale including a stop blocks that name")
read("../teams/creative_friction/Plan.md", "Require a half-day of agreement before buying")
read("../teams/turnover_question/Plan.md", "PIP-184", "Turnover objection to Momentum")
read("costs/churn/rule.py", "up != previous", "switches <= 1")
read("support/blocks.py", "cohort[:100]", "cohort[-100:]")
read("affordable/Plan.md", "until a different asset settles")
read("feasible/Plan.md", "Remove only votes")
read("ideas/round25/Plan.md", "limit purchase debits to $0.62 per rolling seven days")
read("ideas/round35/Plan.md", "D+7h", "D+8h", "strictly below")


def next_review(sale_offset):
    return 6 * (sale_offset // 6 + 1)


def request(repeat, prior_gate, next_gate, end, renewed):
    # Inputs are abstract flags, not appointments or fills.
    return repeat == "held" and prior_gate and next_gate and 49 < end and not renewed


def bounds():
    review = 24
    observed = [t for t in range(0, review + 1, 6) if t + 1 < review]
    repeat = max(observed)
    assert (repeat - 1, repeat, repeat + 1) == (17, 18, 19)
    assert review + 1 > review
    assert 25 - 1 == 24 and 49 - 1 == 48 and 49 - 25 == 24
    assert [next_review(t) for t in (24, 25, 48, 49)] == [30, 30, 54, 54]
    assert [next_review(t) + 1 for t in (25, 49)] == [31, 55]
    assert list(range(1, 25)) + list(range(25, 49)) == list(range(1, 49))
    assert Decimal("6.20") / 10 == Decimal("0.62") > Decimal("6.19") / 10
    accepted, tested = [], 0
    for args in product(("held", "other", ""), (False, True), (False, True),
                        (48, 49, 50), (False, True)):
        tested += 1
        if request(*args):
            accepted.append(args)
    assert tested == 72 and accepted == [("held", True, True, 50, False)]
    # Empty-price clock challenge. Stop labels refer only to relative hours.
    def fixture(extend, stop_hour):
        assessed = stop_hour is None or stop_hour >= review
        scheduled = 49 if assessed and extend else 25
        interrupted = stop_hour is not None and stop_hour < scheduled
        return assessed, stop_hour if interrupted else scheduled, interrupted

    examples = [
        (True, 23, (False, 23, True)),
        (True, 24, (True, 24, True)),
        (False, 25, (True, 25, False)),
        (True, 25, (True, 25, True)),
        (True, 48, (True, 48, True)),
        (True, 49, (True, 49, False)),
        (True, None, (True, 49, False)),
    ]
    for renew, shock, expected in examples:
        assert fixture(renew, shock) == expected
    return {"eligible_prior_review_offsets": observed, "repeat_close_review_open": [17, 18, 19],
            "decision": review, "baseline_sale": 25, "latest_sale": 49, "maximum_hours_held": 48,
            "ordinary_next_review_and_open": [30, 31], "extended_next_review_and_open": [54, 55],
            "synthetic_cases": tested, "synthetic_requests": len(accepted),
            "synthetic_stop_boundary_cases": len(examples)}


summary = {"catalog": counts, "later_parent_references": {p: parent[0][p] for p in policies},
           "timing": bounds(), "economic_outcomes_read": False, "historical_prices_read": False}
if sys.argv[1:] == ["baseline"]:
    print(summary["timing"])
    raise SystemExit(0)
read("ideas/round43/Plan.md", "D+18 original nomination", "D+17 close and D+19 opening",
     "At D+24", "D+49 opening fits strictly before the end", "No later renewals.",
     "remaining settled cash", "D+24 stop overrides", "D+31")


def store(filename, values, write=False):
    raw = (json.dumps(values, indent=2, sort_keys=True) + "\n").encode()
    file = here / filename
    if write:
        with file.open("xb") as handle:
            handle.write(raw)
    assert file.read_bytes() == raw
    return sha256(raw).hexdigest()


assert sys.argv[1:] in ([], ["save"])
save = bool(sys.argv[1:])
summary["inputs_sha256"] = store("Pins.json", pins, save)
summary["program_sha256"] = sha256(Path(__file__).read_bytes()).hexdigest()
print(len(pins), "sources", summary["inputs_sha256"], summary["program_sha256"])
print("Receipt", store("Check.json", summary, save))
