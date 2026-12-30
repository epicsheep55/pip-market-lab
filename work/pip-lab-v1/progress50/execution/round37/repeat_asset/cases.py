"""Synthetic pool label and ordering controls. Each call constructs new objects."""
from itertools import product
from pathlib import Path
from runpy import run_path


def _label_pairs():
    labels = ("Raydium", "Raydium CP", "Raydium CLMM")
    yield from product(labels, repeat=2)


def _bridges(row, side):
    token = row["buy"]["outputMint"]
    return [leg["swapInfo"] for leg in row[side]["routePlan"]
            if token not in (leg["swapInfo"]["inputMint"], leg["swapInfo"]["outputMint"])]


def cases():
    s = run_path(str(Path(__file__).resolve().parents[1] / "seed.py"))
    seed, b, c = s["seed"], s["B"], s["C"]
    # Distinct canonical 32-byte base58 keys, including case-sensitive aliases.
    d, e = ("1" * 31 + suffix for suffix in ("A", "a"))
    assert len({b, c, d, e, s["U"], s["W"], s["P"], s["T"]}) == 8

    def example(key, conflict, text, split=False):
        return seed(key, "hold" if conflict else "keep",
                    "contradiction" if conflict else "consistent", text, split=split)

    for n, (left, right) in enumerate(_label_pairs()):
        for same in (True, False):
            row = example(f"across_{'same' if same else 'distinct'}_{n}", same and left != right,
                          "Match labels by pool across opposite directions." if same
                          else "Different bridge pools may name different venues.")
            _bridges(row, "buy")[0].update(ammKey=b, label=left)
            _bridges(row, "sale")[0].update(ammKey=b if same else c, label=right)
            yield row
        for side, other in (("buy", "sale"), ("sale", "buy")):
            row = example(f"inside_{side}_{n}", left != right,
                          "A repeated key in one split must keep the same venue.", True)
            first, second = _bridges(row, side)
            first.update(ammKey=b, label=left)
            second.update(ammKey=b, label=right)
            for part, pool in zip(_bridges(row, other), (d, e), strict=True):
                part.update(ammKey=pool)
            yield row

    # Compare by key, not by branch ordinal. A mismatch can be in either branch.
    for reverse_buy, reverse_sale, changed in product((False, True), (False, True), ("none", "b", "c")):
        id_ = f"branch_order_{int(reverse_buy)}{int(reverse_sale)}_{changed}"
        row = example(id_, changed != "none", "Compare split venues after reordering by pool.", True)
        for side, reverse in (("buy", reverse_buy), ("sale", reverse_sale)):
            first, second = _bridges(row, side)
            first.update(ammKey=b, label="Raydium CP" if side == "sale" and changed == "b" else "Raydium")
            second.update(ammKey=c, label="Raydium CP" if side == "sale" and changed == "c" else "Raydium CLMM")
            if reverse:
                steps = row[side]["routePlan"]
                i = 0 if side == "buy" else 1
                steps[i], steps[i+1] = steps[i+1], steps[i]
        yield row

    for side, other in (("buy", "sale"), ("sale", "buy")):
        row = example(f"key_case_{side}", False, "Base58 pool IDs differing in case are distinct.")
        _bridges(row, side)[0].update(ammKey=d, label="Raydium")
        _bridges(row, other)[0].update(ammKey=e, label="Raydium CP")
        yield row
        row = seed(f"hop_order_{side}", "hold", "original_hold",
                   "Reversing bridge and candidate steps breaks route continuity.")
        row[side]["routePlan"].reverse()
        yield row
        for n, alias in enumerate(("raydium", "Raydium CP ", "Raydium CPMM")):
            row = seed(f"venue_alias_{side}_{n}", "hold", "original_hold",
                       "Venue aliases are outside the exact supported label set.")
            _bridges(row, side)[0].update(label=alias)
            yield row
        row = seed(f"target_alias_{side}", "hold", "original_hold",
                   "A bridge cannot borrow the audited candidate pool key.")
        _bridges(row, side)[0].update(ammKey=s["P"])
        yield row


def _test():
    from collections import Counter, defaultdict

    rows = list(cases())
    assert rows == list(cases())
    assert len({r["id"] for r in rows}) == len(rows) == 60
    assert Counter(r["kind"] for r in rows) == dict(consistent=24, contradiction=26, original_hold=10)
    seen = set()
    for r in rows:
        assert r["buy"]["otherAmountThreshold"] == r["sale"]["inAmount"] == "992600"
        labels = defaultdict(set)
        original = True
        for side in ("buy", "sale"):
            steps = r[side]["routePlan"]
            target = r["candidate"]["pair"]
            tpos = len(steps) - 1 if side == "buy" else 0
            for i, leg in enumerate(steps):
                info = leg["swapInfo"]
                assert id(info) not in seen
                seen.add(id(info))
                key, label = info["ammKey"], info["label"]
                labels[key].add(label)
                if i == tpos:
                    original &= key == target and label == "Pump.fun Amm"
                else:
                    original &= key != target and label in {"Raydium", "Raydium CLMM", "Raydium CP"}
        contradiction = any(len(names) > 1 for names in labels.values())
        kind = "original_hold" if not original else "contradiction" if contradiction else "consistent"
        assert (r["kind"], r["expect"]) == (kind, "keep" if kind == "consistent" else "hold")
    print("60 distinct synthetic pairs: 24 consistent, 26 contradictions, 10 prior holds")


if __name__ == "__main__":
    _test()
