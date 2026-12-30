"""Synthetic cases for PIP-395. No archived data."""
from decimal import Decimal as D


def test(gate):
    evaluate, names = gate["evaluate"], gate["SYMS"]
    total = 0

    def check(condition):
        nonlocal total
        if not condition:
            raise AssertionError(total + 1)
        total += 1

    def paths(events):
        x = {s: [D(100)] * 144 for s in names}
        for i in range(24):
            for s in names:
                x[s].append(x[s][-1] + events.get(i, {}).get(s, 0))
        return x

    empty = paths({})
    for record in (empty, paths({i: dict.fromkeys(names, -1) for i in range(24)})):
        result = evaluate(record)
        check(result["ties"] == 0 and result["maximum"] == result["winner"] == "")
    for name in names:
        peers = [s for s in names if s != name]
        down = dict.fromkeys(peers[:4], -1)
        back = dict.fromkeys(peers[:4], 30)
        for w in range(1, 24):
            events = {i: down for i in range(w)}
            events[0] = {**down, name: 1}
            events[w] = back
            r = evaluate(paths(events))
            check(r[name] == f"{w}/1/0" and r["maximum"] == f"1/{w}" and r["winner"] == name)
            check(all(r[s] == "0/0/1" for s in peers[:4]))
            check(r["ties"] == 1 and r["rising"] == 5)
        for k in range(24):
            r = evaluate(paths({k: {**down, name: 1}, (k+1) % 24: back}))
            check(r[name] == "1/1/0" and r["winner"] == name)
        r = evaluate(paths({0: {**down, name: 1, peers[-1]: 1}, 1: back}))
        check(r["ties"] == 2 and r["maximum"] == "1/1" and r["winner"] == "")
        r = evaluate(paths({0: {**down, name: 1}, 1: {**back, name: -3}}))
        check(r["rising"] == 4 and r["winner"] == name)
        r = evaluate(paths({0: {**down, name: 1}, 1: {**back, name: 1}}))
        check(r["maximum"] == "22/23" and r[name] == "1/1/1")
        r = evaluate(paths({0: {**down, name: 1}}))
        check(r["maximum"] == "1/1" and r["rising"] == 1 and r["winner"] == "")
    r = evaluate(paths({0: dict.fromkeys(names, -1), 1: dict.fromkeys(names, 3)}))
    check(r["maximum"] == "-1/23" and r["ties"] == 7 and r["winner"] == "")
    r = evaluate(paths({0: dict.fromkeys(names[:4], -1), 1: dict.fromkeys(names[:4], 3)}))
    check(r["maximum"] == "0/1" and r["ties"] == 3 and r["winner"] == "")
    malformed = [{}, {**empty, "ABC": empty["BNB"]}, {**empty, "ETH": empty["ETH"][1:]}]
    for value in (D(0), D(-1), D("NaN"), D("Infinity"), 1.0):
        malformed.append({**empty, "SOL": [value, *empty["SOL"][1:]]})
    for sample in malformed:
        try:
            evaluate(sample)
        except ValueError:
            check(True)
        else:
            raise AssertionError("Unexpected valid fixture")
    return total
