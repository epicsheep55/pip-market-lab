"""PIP-390. Compare case counts across charges and frozen omissions.

Equal counts, even with equal turnover, cannot identify the individual trades.
The original labels follow round45/compare.py:11-14.
"""
from fractions import Fraction
from itertools import product


RULES = ("daily", "25", "27", "29", "31", "35", "37", "41", "43")
WINDOWS = ("full", "restart")
FEEDS = ("kucoin", "binance")
CHARGES = (0, 200)
SCOPES = ("whole", "dropped")
MONEY = ("principal", "gross", "net", "fees", "drag")
LABELS = ("rule", "window", "feed", "micro", "scope")


def _require(ok, message):
    if not ok:
        raise ValueError(message)


def _index(rows):
    expected = set(product(RULES, WINDOWS, FEEDS, CHARGES, SCOPES))
    index = {}
    for row in rows:
        _require(type(row) is dict and type(row.get("micro")) is int
                 and all(type(row.get(k)) is str for k in (*LABELS, "leader") if k != "micro"),
                 "missing or malformed labels")
        key = tuple(row[k] for k in LABELS)
        _require(key in expected and key not in index, "unexpected or duplicate case")
        _require(row["leader"] == row["leader"].strip(), "ambiguous leader")
        n = row.get("sales")
        _require(type(n) is int and n >= 0 and all(type(row.get(k)) is Fraction for k in MONEY),
                 "missing or inexact case amounts")
        _require(row["principal"] >= 0 and (row["principal"] > 0) == (n > 0)
                 and row["fees"] >= 0 and row["drag"] >= 0
                 and row["gross"] - row["fees"] - row["drag"] == row["net"],
                 "inconsistent financial amounts")
        _require(n > 0 or not any(row[k] for k in MONEY), "nonzero amounts without sales")
        index[key] = row
    _require(index.keys() == expected, "missing member of frozen comparison grid")
    return index


def _summarize(index, windows):
    groups = {scope: dict(equal_sales=0, unequal_sales=0, more_at_200=0,
                          fewer_at_200=0, equal_sales_different_principal=0)
              for scope in SCOPES}
    pairs = changed = none = 0
    for key in product(RULES, windows, FEEDS):
        pairs += 1
        for fee in CHARGES:
            whole, dropped = (index[key + (fee, scope)] for scope in SCOPES)
            _require(whole["leader"] == dropped["leader"], "omission changes leader label")
            if not whole["leader"]:
                none += 1
                _require(whole["net"] <= 0 and all(whole[k] == dropped[k] for k in ("sales", *MONEY)),
                         "no-leader case changed or has positive net")
            else:
                _require(dropped["sales"] < whole["sales"]
                         and dropped["principal"] < whole["principal"]
                         and dropped["net"] < whole["net"]
                         and dropped["fees"] <= whole["fees"]
                         and dropped["drag"] <= whole["drag"],
                         "omission must remove sales and a positive net contribution")
        changed += index[key + (0, "whole")]["leader"] != index[key + (200, "whole")]["leader"]
        for scope in SCOPES:
            low, high = (index[key + (fee, scope)] for fee in CHARGES)
            group = groups[scope]
            if high["sales"] == low["sales"]:
                group["equal_sales"] += 1
                group["equal_sales_different_principal"] += high["principal"] != low["principal"]
            else:
                group["unequal_sales"] += 1
                group["more_at_200" if high["sales"] > low["sales"] else "fewer_at_200"] += 1
    return dict(rows=4 * pairs, fee_pairs=pairs, changed_leader=changed,
                unchanged_leader=pairs - changed, omission_pairs=2 * pairs,
                no_leader=none, omitted_leader=2 * pairs - none, by_scope=groups)


def check(rows):
    """Validate all 72 paired omissions, then count 36 fee pairs per scope."""
    index = _index(rows)
    result = _summarize(index, WINDOWS)
    result["by_window"] = {w: _summarize(index, (w,)) for w in WINDOWS}
    return result


def tests():
    """Synthetic cases only. No archived sales or prices are read."""
    from json import dumps
    rows = []
    for rule, window, feed, fee, scope in product(RULES, WINDOWS, FEEDS, CHARGES, SCOPES):
        leader = "X"
        n = 3
        if rule == "daily" and window == "full" and feed == "kucoin" and fee:
            leader, n = "Y", 2
        if rule == "25" and window == "restart" and feed == "binance":
            leader, n = "", 0 if not fee else 1
        retained = n - int(bool(leader) and scope == "dropped")
        principal = retained * Fraction(499 if fee else 500, 1000)
        gross = Fraction(int(bool(leader) and scope == "whole"), 20)
        fees = retained * Fraction(1000 + fee * 2, 1_000_000)
        drag = Fraction(retained, 1000)
        rows.append(dict(rule=rule, window=window, feed=feed, micro=fee, scope=scope,
                         sales=retained, principal=principal, leader=leader,
                         gross=gross, net=gross - fees - drag, fees=fees, drag=drag))
    result = check(rows[::-1])
    dumps(result, allow_nan=False)
    count = 0
    for field, expected in (("rows", 144), ("fee_pairs", 36), ("changed_leader", 1),
                            ("unchanged_leader", 35), ("omission_pairs", 72),
                            ("no_leader", 2), ("omitted_leader", 70)):
        if result[field] != expected:
            raise AssertionError(field)
        count += 1
    for scope in SCOPES:
        if result["by_scope"][scope] != dict(equal_sales=34, unequal_sales=2, more_at_200=1,
                                              fewer_at_200=1, equal_sales_different_principal=34):
            raise AssertionError(scope)
        count += 1
    if result["by_window"]["full"]["changed_leader"] != 1 or result["by_window"]["restart"]["no_leader"] != 2:
        raise AssertionError("windows")
    count += 1

    def reject(candidate, label):
        nonlocal count
        try:
            check(candidate)
        except ValueError:
            count += 1
            return
        raise AssertionError(label)

    reject(rows[1:], "missing partner")
    reject(rows[4:], "whole four-way cell absent")
    reject(rows + [rows[0]], "duplicate")
    for changes in (dict(micro=False), dict(feed="elsewhere"), dict(scope="whole"),
                    dict(leader="Y"), dict(sales=4), dict(sales=3), dict(principal=rows[0]["principal"]),
                    dict(sales=True), dict(principal=None), dict(fees=None), dict(net=Fraction(1)),
                    dict(net=rows[0]["net"], gross=rows[0]["net"] + rows[1]["fees"] + rows[1]["drag"])):
        reject([rows[0], dict(rows[1], **changes), *rows[2:]], tuple(changes))
    nonleader = next(i for i, r in enumerate(rows) if not r["leader"] and r["micro"] and r["scope"] == "dropped")
    for changes in (dict(sales=2), dict(principal=Fraction(1, 2)),
                    dict(net=rows[nonleader]["net"] - 1, gross=Fraction(-1))):
        candidate = rows.copy()
        candidate[nonleader] = dict(rows[nonleader], **changes)
        reject(candidate, "no-leader values changed")
    return count
