"""Read-only repeat by default. No market data."""
from datetime import datetime
from decimal import Decimal, localcontext
from hashlib import sha256
import json
import math
from pathlib import Path
import random
import runpy
import sys

here = Path(__file__).resolve().parent
parent = here.parent
sys.path.insert(0, str(here))
from tests import KEYS, exercise, make, oracle, require

LEAD = "bc738cb137aa2592303264e5da9f77469be991bcd71fecae573950faa584afbf"
REVIEW = "278a3a9c2b2cc2888b996f80e9276b79246989e9105a9b5c2cb103dfe4718567"


def sha(path):
    return sha256(path.read_bytes()).hexdigest()


def check_pins():
    for manifest, pin, field in ((here / "Seal.json", REVIEW, "pins"), (parent / "Method.json", LEAD, "sha256")):
        require(sha(manifest) == pin, "method changed")
        for name, digest in json.loads(manifest.read_bytes())[field].items():
            require(sha(manifest.parent / name) == digest, "source changed")


def hard_pairs():
    """Tightly spaced growth pairs across scales, including unequal ratios that round alike."""
    gen = random.Random(227)
    for k in range(2048):
        ex, ey, ez = [gen.randrange(-1010, 1010) for _ in range(3)]
        q, p = [1.0 + gen.random() for _ in range(2)]
        if k % 2:
            p, q = min(p, q), max(p, q)
        base = math.ldexp(p, ex), math.ldexp(q, ex)
        end1 = math.nextafter(math.ldexp(q, ey), math.inf)
        end2 = math.nextafter(math.ldexp(q, ez), 0.0)
        yield make((math.ldexp(p, ey), end1), (math.ldexp(p, ez), end2), base)


def return_check():
    with localcontext() as ctx:
        ctx.prec = 50
        rate = (Decimal(88000) / Decimal(40000)) ** (Decimal(1) / 12) - 1
        return {str(n): {"single_month_percent": str(Decimal(4000) / (4000 * n) * 100),
                         "constant_compounded_percent": str((rate * 1000 / n).quantize(Decimal("0.000001")))}
                for n in [1, 2]}


def run():
    check_pins()
    a, b = [runpy.run_path(str(location / "rule.py")) for location in (parent, here)]
    for module in (a, b):
        require((module["NAME"], module["SYMBOLS"]) == ("Company strength", KEYS), "header")
    lead = exercise(a["weights"])
    ref = exercise(b["weights"])
    require(ref == lead, "unequal test sets")
    examples = 0
    rounding = 0
    for h in hard_pairs():
        gold = oracle(h)
        require(a["weights"](h) == b["weights"](h) == gold, "near cutoff")
        examples += 1
        approximate = {k for k, prices in h.items() if k != "SPY" and
                       prices[-1]/prices[0] > max(1.0, h["SPY"][-1]/h["SPY"][0])}
        rounding += int(approximate != set(gold) - {"SPY"})
    check_pins()
    return {"task": "PIP-227", "methods": {"lead": LEAD, "reviewer": REVIEW},
            "verification_sha256": sha(Path(__file__)), "synthetic_only": True,
            "shared_cases": lead, "extra_near_cutoff": examples, "disagreements": 0,
            "binary64_division_would_change": rounding,
            "single_stock_gain_percent_with_flat_fund_and_no_cost": return_check()}


if __name__ == "__main__":
    require(sys.version_info[:2] == (3, 12) and sys.dont_write_bytecode and sys.flags.isolated and
            sys.flags.no_site and __debug__, "use Python 3.12 -B -I -S")
    require(sys.argv[1:] in ([], ["record"]), "unknown mode")
    blob = (json.dumps(run(), sort_keys=True, indent=2) + "\n").encode()
    out = here / "Match.json"
    if sys.argv[1:] == ["record"]:
        with out.open("xb") as f:
            f.write(blob)
    require(out.read_bytes() == blob, "verification changed")
    print(sha(out))
    print(blob.decode())
