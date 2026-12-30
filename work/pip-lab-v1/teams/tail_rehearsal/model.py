"""PIP-89. Finite synthetic fixture language, no file access or account integration."""
import json


# Reproduce the four arithmetic changes in the frozen PIP-43 challenge.
# Action, cash millionths, token-unit change. Fee is in native billionths.
EVENTS = (("purchase", -500000, 10), ("partial", 320000, -5),
          ("last", 200000, -5), ("fee_only", 0, 0))
FEE = 5000


def check_index(i):
    if type(i) is not int or i not in (1, 2, 3, 4):
        raise ValueError("Synthetic event index")


def encoded(row):
    return json.dumps(row, ensure_ascii=True, allow_nan=False, separators=(",", ":")).encode("ascii")


def marker(i):
    check_index(i)
    # Artificial labels and deterministic dates. No actual identity or transaction is used.
    return encoded(dict(utc=f"2000-01-01T00:00:0{i}+00:00", at=946684800+i,
                        event="failed" if i == 4 else "finalized", signature=f"example-{i}",
                        cycle=i, action=EVENTS[i-1][0], slot=10+i))


def bundle(i):
    """Four closed witnesses. Every economic effect predates the separator question."""
    check_index(i)
    out = dict(reservation=[], finalized=[], book=[], archive=[])
    money = 7500000
    native = 10000000
    units = 0
    for j, (action, delta, change) in enumerate(EVENTS[:i], 1):
        identity = dict(ref=f"example-{j}", index=j, action=action)
        before = dict(money=money, native=native, units=units)
        out["reservation"].append(dict(identity, prior=before, fee=FEE, slot_floor=9+j))
        money += delta
        native -= FEE
        units += change
        out["finalized"].append(dict(identity, final=True, success=j != 4, slot=10+j,
                                     money_delta=delta, native_delta=-FEE, unit_delta=change))
        out["book"].append(dict(identity, money=money, native=native, units=units, postings=j))
        out["archive"].append(dict(identity, slot=10+j, success=j != 4, money_delta=delta,
                                   units_delta=change, fee=FEE, after_money=money,
                                   after_native=native, after_units=units, marker=marker(j).decode("ascii")))
    return out


def same(actual, expected):
    """Exact schemas and types, including distinctions such as 1, 1.0 and true."""
    if type(actual) is not type(expected):
        return False
    if type(expected) is dict:
        return (len(actual) == len(expected) and all(type(k) is str for k in actual)
                and all(k in actual and same(actual[k], v) for k, v in expected.items()))
    if type(expected) is list:
        return len(actual) == len(expected) and all(same(a, b) for a, b in zip(actual, expected))
    return actual == expected


def plan(proof, raw):
    """Return None for hold, b'' for an exact finished journal, or a proposed append suffix.

    Only the enumerated artificial histories have a valid reading. No JSON recovery or truncation.
    """
    if type(raw) is not bytes or type(proof) is not dict or type(proof.get("reservation")) is not list:
        return None
    n = len(proof["reservation"])
    if not 1 <= n <= 4 or not same(proof, bundle(n)):
        return None
    position = 0
    for i in range(1, n+1):
        row = marker(i)
        if position == len(raw):
            return row + b"\n" if i == n else None
        if not raw.startswith(row, position):
            return None
        position += len(row)
        if position == len(raw):
            if i == n:
                return b"\n"
            if i == n-1:
                return b"\n" + marker(n) + b"\n"
            return None
        if raw.startswith(b"\r\n", position):
            position += 2
        elif raw.startswith(b"\n", position):
            position += 1
        else:
            return None
    return b"" if position == len(raw) else None
