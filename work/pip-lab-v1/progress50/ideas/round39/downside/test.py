"""PIP-365 synthetic-only challenge of the pinned choice and summary functions."""
from collections import Counter
from fractions import Fraction as Q
from hashlib import sha256
from pathlib import Path
from runpy import run_path

folder = Path(__file__).resolve().parent
code = folder.parent / "metrics.py"
pin = sha256(code.read_bytes()).hexdigest()
assert pin == "3818b088bf839807aa0f87e277279afc68d02b737028d4596a8d28de2e70f0a8"
print("metrics.py SHA-256", pin)
gate = run_path(str(code))
choice, summarize = gate["choice"], gate["summarize"]
fixtures = run_path(str(folder / "fixtures.py"))
symbols, unit, amount = (fixtures[k] for k in ("SYMBOLS", "UNIT", "amount"))
pick = symbols[0]
totals = Counter()


def expect(group, *conditions):
    if not all(conditions):
        raise AssertionError((group, totals[group], conditions))
    totals[group] += 1


def order(k, micro=0):
    if isinstance(k, str):
        return {"status": k}
    return dict(status="ok", gross=Q(21 + 100*k, 10_000), net=amount(k, micro))


def row(steps, micro=0):
    return {s: order(k, micro) for s, k in zip(symbols, steps, strict=True)}


for fee in (0, 200):
    a = choice(pick, row([1] + [0]*6, fee))
    b = choice(pick, row([1, 3, "close", "open", "close", "open", "close"], fee))
    result = summarize([a, b])
    expect("weighting", (a["peers"], b["peers"]) == (6, 1),
           (a["gap"], b["gap"]) == (unit, -2*unit),
           result["matched"] == 2, result["peer_orders"] == 7,
           result["gap"] == result["median_gap"] == -unit/2,
           (6*a["gap"] + b["gap"])/7 == 4*unit/7,
           b["pick_net"] - b["peer_net"]/6 > 0,
           result["pick_net"] == unit-Q(2*fee, 1_000_000),
           result["peer_net"] == 3*unit/2-Q(2*fee, 1_000_000),
           result["pick_gross"] == Q(".0121"), result["peer_gross"] == Q(".0171"),
           result["pick_cost"] == Q(".0121") - amount(1, fee),
           result["peer_cost"] == Q(".0171") - (amount(0, fee)+amount(3, fee))/2)

# Every nominee, including ZEC. Exercise all 64 possible eligible-peer subsets.
for nominee in symbols:
    others = [s for s in symbols if s != nominee]
    for mask in range(64):
        rows = {nominee: order(0)}
        eligible = []
        for i, s in enumerate(others):
            if mask & (1 << i):
                eligible.append(s)
                rows[s] = order(i % 4)
            else:
                rows[s] = order("open" if i % 2 else "close")
        r = choice(nominee, dict(reversed(rows.items())))
        peer = sum((rows[s]["net"] for s in eligible), Q(0))/len(eligible) if eligible else None
        expect("eligible subsets", r["category"] == ("matched" if eligible else "sole"),
               r["pick_net"] == Q(0), r["peers"] == len(eligible), r["peer_net"] == peer,
               r["gap"] == (-peer if eligible else None), r["peer_symbols"].split() == eligible)

a = choice(pick, row([1] + [0]*6))
b = choice(pick, row([1, 3, "close", "open", "close", "open", "close"]))
blank = choice("", {})
tie = choice(pick, row([0]*7))
sole = choice(pick, row([1] + ["close"]*6))
none = choice(pick, row(["open"]*7))
denied = [choice(pick, row([reason] + [3]*6)) for reason in ("close", "open")]
for records in ([], [blank], [none, sole, *denied]):
    q = summarize(records)
    expect("dormant", q["matched"] == q["peer_orders"] == q["vs_peer_tie"] == 0,
           q["gap"] is q["median_gap"] is q["pick_net"] is None)
q = summarize([blank, none, sole, *denied, tie])
expect("coverage", q["nominations"] == 5, q["matched"] == q["sole"] == q["no_eligible"] == 1,
       q["failed_with_peers"] == 2, q["refused_open"] == 2, q["refused_close"] == 1,
       q["vs_cash_tie"] == q["vs_peer_tie"] == q["peers_vs_cash_tie"] == 1,
       q["gap"] == q["pick_net"] == q["peer_net"] == 0)
mixed = summarize([a, b, tie])
expect("signs", mixed["gap"] == -unit/3, mixed["median_gap"] == 0,
       all(mixed["vs_peer_"+t] == 1 for t in ("ahead", "tie", "behind")))

for absent in symbols:
    for problem in ("missing", "unresolved", "absent"):
        inputs = row([1]*7)
        if problem == "absent":
            del inputs[absent]
        else:
            inputs[absent] = order(problem)
        bad = choice(pick, inputs)
        q = summarize([a, blank, bad])
        expect("incomplete", bad["category"] == "missing", bad["peers"] is None,
               q["missing_pick"] == int(absent == pick), q["missing_peer"] == int(absent != pick),
               q["incomplete"] == q["matched"] == 1,
               all(q[k] is None for k in (*gate["VALUES"], "median_gap")),
               all(q[side+"_"+t] is None for side in ("vs_peer", "vs_cash", "peers_vs_cash")
                   for t in ("ahead", "tie", "behind")))
for group, n in totals.items():
    print(group, n)
print("Total scenarios", sum(totals.values()))
