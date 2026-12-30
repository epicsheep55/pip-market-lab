"""Two hand-derived examples designed to catch accidental fill-price sizing."""
import hashlib
import json
import runpy
from pathlib import Path

here = Path(__file__).resolve().parent
assert __debug__
results = json.loads((here / "Results.json").read_text())
for name, expected in results["hashes"].items():
    assert hashlib.sha256((here / name).read_bytes()).hexdigest() == expected
for record in json.loads((here / "Lock.json").read_text()):
    assert results["hashes"][Path(record["Path"]).name] == record["Hash"].lower()
simulate = runpy.run_path(str(here / "review.py"))["simulate"]


def example(first, second):
    sequence = [[(f"2020-0{month}-0{i}", {"SPY": multiplier})
                 for i, multiplier in enumerate(factors, 1)]
                for month, factors in enumerate((first, second), 1)]
    return simulate(sequence, [{"SPY": .5}] * 2, "synthetic", "standard", .0005, 0, 2)[4]


# Month 1 spends $20,011 incl. charges, ending with $10,000 invested.
# The planned $4,994.50 buy must still fill after the price doubles on day 1.
no_sale = example([1, 1, 1, .5], [2, 1, 1, 1])
assert abs(no_sale - (19989 - 4994.5 - 3.49725 + 24994.5 - 13.49725)) < 1e-7

# $30,000 invested, $19,989 cash. Plan to sell $5,005.50 at the old price.
# It doubles before the sell, giving $10,011 gross. The leftover $49,989
# drops to $12,497.25 on day 3. Reserve $8,748.37225 to buy on day 4,
# independent of day 4's doubling. Charges include the final full exit.
sale = example([1, 1, 1, 1.5], [2, 1, .25, 2])
assert abs(sale - (19989 + 10011 - 6.0055 - 8748.37225 - 5.374186125
                   + 24994.5 + 8748.37225 - 17.871436125)) < 1e-7
print("Two gap tests passed", no_sale, sale)
