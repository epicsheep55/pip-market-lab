"""PIP-332. Offline raw quantities only. Run with Python 3.12 -B -I -S."""
import ast
from collections import Counter
from dataclasses import dataclass, replace
from hashlib import sha256
from itertools import product
import json
from pathlib import Path
import sys


HERE = Path(__file__).resolve().parent
LAB = HERE.parents[2]
PINS = {
    "live33/fixed/operator/trial04/data/entry_quotes.py":
        "52456de567be627adaf8942f4c05c880bbacb1c9665d7ce2e88b8a6a6e9c148f",
    "progress50/execution/round57/adapter.py":
        "b3b7a65f55a0419829fcdcab73f38f8fc5d854da06fc922939f4469500a0ef83",
}
MAX = 2**64 - 1


def check(condition, label):
    if not condition:
        raise AssertionError(label)


def sources():
    # Check the saved predicate trees, without importing or running project code.
    for name, expected in PINS.items():
        body = (LAB / name).read_bytes()
        check(sha256(body).hexdigest() == expected, name)
        trees = {ast.dump(x) for x in ast.walk(ast.parse(body))}
        expressions = [
            "type(bps) is not int or not 0 <= bps <= 75 or "
            "abs(minimum * 10000 - out * (10000 - bps)) >= 10000 "
            "or minimum > out or minimum * 10000 < out * 9925",
            'data.get("inAmount") != str(raw)',
            'type(value) is str and 0 < len(value) <= 20 and value.isascii() '
            'and value.isdecimal() and value[0] != "0" and int(value) < 2**64',
        ] if name.endswith("entry_quotes.py") else [
            'q["slippageBps"] <= event["slip_bps"] == 74',
            '9926 * expected <= 10000 * minimum <= 10000 * expected',
            'b["minimum_raw"] == s["input_raw"] == minima["token_units"] == str(c["tokens"])',
            's["minimum_raw"] == minima["micro_usdc"] == str(c["back"])',
        ]
        for expr in expressions:
            check(ast.dump(ast.parse(expr, mode="eval").body) in trees, expr)


def source(out, minimum, bps):
    return (1 <= minimum <= MAX and 1 <= out <= MAX and
            not (type(bps) is not int or not 0 <= bps <= 75 or
                 abs(minimum * 10000 - out * (10000 - bps)) >= 10000 or
                 minimum > out or minimum * 10000 < out * 9925))


def adapter(out, minimum, bps):
    return (source(out, minimum, bps) and bps <= 74 and
            9926 * out <= 10000 * minimum <= 10000 * out)


def enumerate_range(start, stop, rates):
    totals = Counter()
    by_rate = {}
    for rate in rates:
        count = Counter()
        for nominal in range(start, stop):
            # Independent whole-unit loss calculation. The only possible
            # losses are floor or ceiling of nominal * rate / 10000.
            smaller, rem = divmod(nominal * rate, 10000)
            larger = smaller + int(rem != 0)
            legal = {nominal - loss for loss in (smaller, larger)
                     if loss <= nominal * 75 // 10000 and loss < nominal}
            tighter = {x for x in legal if rate <= 74 and
                       nominal - x <= nominal * 74 // 10000}
            observed = set()
            kept = set()
            for minimum in range(nominal - larger - 1, nominal - smaller + 2):
                count["probes"] += 1
                if source(nominal, minimum, rate):
                    observed.add(minimum)
                if adapter(nominal, minimum, rate):
                    kept.add(minimum)
            check((observed, kept) == (legal, tighter), (nominal, rate))
            count["nominal_rate_pairs"] += 1
            count["two_source_minima"] += len(legal) == 2
            count["two_adapter_minima"] += len(tighter) == 2
            count["source_minima"] += len(legal)
            count["adapter_minima"] += len(tighter)
            if rate == 75:
                count["loose_rate_same_minimum_as_74"] += (
                    nominal - nominal * 74 // 10000 in observed)
            if rate == 74:
                check(tighter == {nominal - smaller}, "exact 74 floor")
        totals.update(count)
        by_rate[str(rate)] = dict(count)
    return {"totals": dict(totals), "rates": by_rate}


def amount(value):
    return (type(value) is str and 0 < len(value) <= 20 and value.isascii()
            and value.isdecimal() and value[0] != "0" and int(value) <= MAX)


@dataclass(frozen=True)
class Leg:
    request: str
    echo: str
    nominal: str
    minimum: str
    requested_bp: int = 74
    reported_bp: int = 74


def pair(buy, sale, layer):
    for leg in (buy, sale):
        if not all(amount(x) for x in (leg.request, leg.echo, leg.nominal, leg.minimum)):
            return False
        if not (type(leg.requested_bp) is int and leg.requested_bp == 74 and
                leg.request == leg.echo):
            return False
        predicate = source if layer == "source" else adapter
        if not predicate(int(leg.nominal), int(leg.minimum), leg.reported_bp):
            return False
        if layer == "exact" and leg.reported_bp != 74:
            return False
    return buy.request == "500000" and sale.request == buy.minimum


def choice(n, rate, high):
    loss = (n * rate + (0 if high else 9999)) // 10000
    return str(n - loss)


def joint():
    counts = Counter()
    for b, s, bh, sh in product((73, 74, 75), (73, 74, 75), (False, True), (False, True)):
        buy = Leg("500000", "500000", "1000001", choice(1000001, b, bh), 74, b)
        lots = [buy.minimum, choice(1000001, b, not bh), buy.nominal]
        for request, echo in product(lots, repeat=2):
            sale = Leg(request, echo, "490001", choice(490001, s, sh), 74, s)
            counts["packets"] += 1
            for layer in ("source", "adapter", "exact"):
                good = pair(buy, sale, layer)
                counts[layer] += good
                if good:
                    check(request == echo == buy.minimum, "lot mismatch")
    check(counts == dict(packets=324, source=25, adapter=9, exact=1), counts)
    return dict(counts)


def collisions():
    # Adjacent nominal values straddle a one-unit rise in allowed loss.
    rows = []
    for bn, sn in product((1000135, 1000136), (490135, 490136)):
        buy = Leg("500000", "500000", str(bn), choice(bn, 74, True))
        sale = Leg(buy.minimum, buy.minimum, str(sn), choice(sn, 74, True))
        check(pair(buy, sale, "exact"), "collision case")
        rows.append((buy, sale))
    summaries = {(x.request, x.minimum, y.minimum) for x, y in rows}
    check(len(summaries) == 1 and len(set(rows)) == 4, "projection collision")
    return {"distinct_exact_pairs": len(set(rows)), "distinct_summaries": len(summaries),
            "buy_nominals": [1000135, 1000136], "sale_nominals": [490135, 490136],
            "shared_principal_lot_return": list(next(iter(summaries))),
            "matches_first_complete_amount_record": sum(row == rows[0] for row in rows)}


def malformed():
    buy = Leg("500000", "500000", "1000001", "992601")
    sale = Leg("992601", "992601", "490001", "486375")
    check(pair(buy, sale, "exact"), "control")
    tests = 0
    for idx in range(2):
        for field in ("request", "echo", "nominal", "minimum", "requested_bp", "reported_bp"):
            bad = ([True, None, "74", 74.0, -1, 73, 75, 76] if field.endswith("bp") else
                   [True, None, 0, 1.0, "", "0", "-1", "01", "1.0", "1e5", " 1",
                    "１", str(MAX + 1), "9" * 21])
            for value in bad:
                legs = [buy, sale]
                legs[idx] = replace(legs[idx], **{field: value})
                check(not pair(*legs, "exact"), (idx, field, value))
                tests += 1
    for value in ("499999", "500001", "600000", "820000"):
        check(not pair(replace(buy, request=value, echo=value), sale, "exact"), value)
        tests += 1
    largest = replace(buy, nominal=str(MAX), minimum=choice(MAX, 74, True))
    check(pair(largest, replace(sale, request=largest.minimum, echo=largest.minimum),
               "exact"), "uint64 maximum")
    return {"adverse_held": tests, "positive_controls": 2}


def main():
    check(sys.version_info[:2] == (3, 12), "Python 3.12 required")
    sources()
    result = {
        "scope": "Synthetic Order amount predicates only. No market evidence or authority.",
        "source_sha256": PINS,
        "local_sha256": {p.name: sha256(p.read_bytes()).hexdigest()
                         for p in (HERE / "Plan.md", HERE / "verify.py")},
        "nominal_1_10000": enumerate_range(1, 10001, range(76)),
        "nominal_10001_20000": enumerate_range(10001, 20001, (74, 75)),
        "nominal_uint64_edges": enumerate_range(MAX - 1, MAX + 1, range(76)),
        "joint": joint(), "collision": collisions(), "typed_boundaries": malformed(),
        "market_observations": 0, "verified_trades": 0, "trade_authority": False,
    }
    blob = (json.dumps(result, indent=2, sort_keys=True) + "\n").encode("ascii")
    if sys.argv[1:] == ["--emit"]:
        with (HERE / "Result.json").open("xb") as handle:
            handle.write(blob)
    else:
        check(len(sys.argv) == 1, "use no arguments to verify")
    check(blob == (HERE / "Result.json").read_bytes(), "comparison")
    for section, r in result.items():
        if section.startswith("nominal_"):
            print(section, r["totals"], r["rates"]["74"], r["rates"]["75"])
        elif section in ("joint", "collision", "typed_boundaries"):
            print(section, r)


if __name__ == "__main__":
    main()
