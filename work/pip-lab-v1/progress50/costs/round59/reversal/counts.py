"""Count a synthetic cross-product without treating repeated cells as observations."""
from fractions import Fraction
from itertools import product


SETUPS = frozenset(product((165, 170), ("none", "present", "new")))
FLAGS = ("fits", "passes95", "opening")
AMOUNTS = ("immediate", "released")


def _require(ok, reason):
    if not ok:
        raise ValueError(reason)


def _remember(mapping, key, value, reason):
    _require(mapping.setdefault(key, value) == value, reason)


def _indicators(row):
    joint = row["fits"] and row["passes95"] and row["opening"]
    now, later = row["immediate"] >= 0, row["released"] >= 0
    return dict(fitting=row["fits"], passing95=row["passes95"], opening=row["opening"],
                joint=joint, immediate_nonloss=now, restored_nonloss=later,
                joint_immediate_nonloss=joint and now, joint_restored_nonloss=joint and later)


def summarize(rows):
    """Plain counts use setup labels, weighted counts use copies, incremental counts use (back,rent)."""
    _require(type(rows) is list and len(rows) == 12, "Expected two returns and six setups")
    pairs, setups, distinct, checks, cells = {}, {}, {}, {}, set()
    by_back, by_rent = {}, {}
    for row in rows:
        _require(type(row) is dict, "Expected a comparison record")
        ints = ("principal", "units", "back", "size", "rent", "entry", "exit", "copies")
        _require(all(type(row.get(k)) is int and row[k] > 0 for k in ints), "Invalid quantity or count")
        _require(row["principal"] == 500_000 and row["entry"] == row["exit"] == 50_000,
                 "Changed principal or fee assumption")
        _require(all(type(row.get(k)) is bool for k in FLAGS), "Unknown test outcome")
        _require(all(type(row.get(k)) is Fraction for k in AMOUNTS), "Expected exact cash amounts")
        back, rent = row["back"], row["rent"]
        setup = (row["size"], row.get("bridge"))
        _require(type(setup[1]) is str and setup in SETUPS, "Unknown setup")
        _require((back, setup) not in cells, "Duplicate comparison")
        cells.add((back, setup))
        _remember(pairs, back, (row["units"], row["copies"]), "Inconsistent units or copies")
        _remember(setups, setup, rent, "Deposit varies by return")
        _remember(by_back, back, (row["passes95"], row["released"]), "Deposit affected a pre-rent amount")
        _remember(by_rent, rent, row["fits"], "Entry test varies by return")
        _require(row["released"] > row["immediate"], "Positive deposit was not restored")
        # No bridge required and a reusable bridge can represent distinct states
        # but must have identical incremental economics at the same back and rent.
        key = (back, rent)
        signature = {k: (type(v), v) for k, v in row.items()
                     if k not in ("size", "bridge") and (v is None or type(v) in (int, bool, Fraction))}
        _remember(checks, key, signature, "Equal incremental inputs gave different results")
        distinct.setdefault(key, row)

    _require(len(pairs) == 2 and cells == set(product(pairs, SETUPS)), "Incomplete comparison grid")
    bridge = setups[165, "none"]
    for size in (165, 170):
        destination = setups[size, "none"]
        _require(setups[size, "present"] == destination and setups[size, "new"] == destination + bridge,
                 "Incorrect incremental bridge deposit")
    rates = {(r["released"] - r["immediate"]) / r["rent"] for r in rows}
    _require(len(rates) == 1, "Deposit restoration rates disagree")

    # Count copies once for each original return, not once per displayed setup.
    copies = sum(n for _, n in pairs.values())
    result = dict(unique_returns=len(pairs), pairs=copies, setups=len(setups),
                  incremental_deposit_totals=len(set(setups.values())),
                  incremental_outcomes=len(distinct), comparisons=len(cells),
                  weighted_comparisons=copies * len(setups), independent_observations=0)
    _require(result["weighted_comparisons"] == sum(r["copies"] for r in rows), "Weight mismatch")
    for prefix, records in (("", rows), ("weighted_", rows), ("incremental_", distinct.values())):
        for row in records:
            weight = row["copies"] if prefix == "weighted_" else 1
            for name, passed in _indicators(row).items():
                field = prefix + name
                result[field] = result.get(field, 0) + weight * passed
    return result


def tests():
    rows = []
    for back, copies in ((479_000, 2), (540_000, 3)):
        for size, state in sorted(SETUPS):
            rent = (700_000 if size == 165 else 800_000) + (700_000 if state == "new" else 0)
            cost = 500_000 + Fraction(50_000 + rent, 20)
            released = Fraction(back - 505_000)
            rows.append(dict(principal=500_000, units=90, back=back, copies=copies,
                             size=size, bridge=state, rent=rent, entry=50_000, exit=50_000,
                             fits=cost <= 620_000, passes95=back >= 480_000,
                             opening=100 * (min(485_000, back) - 2_500) > 85 * cost,
                             immediate=released - Fraction(rent, 20), released=released))
    result = summarize(rows)
    totals = dict(unique_returns=2, pairs=5, setups=6, incremental_deposit_totals=4,
                  incremental_outcomes=8, comparisons=12, weighted_comparisons=30,
                  independent_observations=0)
    for name, values in {
        "fitting": (12, 30, 8), "passing95": (6, 18, 4), "opening": (8, 20, 4),
        "joint": (4, 12, 2), "immediate_nonloss": (2, 6, 1), "restored_nonloss": (6, 18, 4),
        "joint_immediate_nonloss": (2, 6, 1), "joint_restored_nonloss": (4, 12, 2),
    }.items():
        for prefix, value in zip(("", "weighted_", "incremental_"), values, strict=True):
            totals[prefix + name] = value
    assert result == totals and all(type(n) is int for n in result.values())
    assert summarize(rows[::-1]) == totals
    assert sum(r["immediate"] == 0 for r in rows) == result["immediate_nonloss"] == 2
    count = 3
    # Select a state with the same deposit as an existing reusable bridge.
    first = next(i for i, r in enumerate(rows) if r["bridge"] == "none")
    invalid = [rows[:-1], rows + [rows[0]], rows[:-1] + [rows[0]]]
    for changes in (dict(copies=True), dict(copies=0), dict(copies=8), dict(units=91),
                    dict(principal=500_001), dict(entry=0), dict(exit=21_000),
                    dict(bridge="unclear"), dict(size=166), dict(rent=1), dict(back=470_000),
                    dict(fits=1), dict(passes95=True), dict(opening=False), dict(immediate=0),
                    dict(immediate=Fraction(-61_001)), dict(released=Fraction(-26_001)),
                    dict(extra_amount=Fraction(0))):
        changed = rows.copy()
        changed[first] = dict(rows[first], **changes)
        invalid.append(changed)
    invalid.append([dict(r, rent=r["rent"] + 1) if r["bridge"] == "new" else r for r in rows])
    for bad in invalid:
        try:
            summarize(bad)
        except ValueError:
            count += 1
        else:
            raise AssertionError("Invalid synthetic grid accepted")
    return count
