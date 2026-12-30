"""Fictional allocations only. No requests, outcomes or external inputs."""


BLOCKS = ("ABBA", "BAAB", "ABBA")
CONDITIONS = {"A": ("order", 74), "B": ("build", 75)}
KEYS = {"slot", "coin", "pool", "amount", "selected", "preflight", "started"}


def _positive(x):
    return type(x) is int and x > 0


def schedule(cycles):
    """One frozen arm per position. Missing cycle = rows None. An unresolved
    position retains earlier assignments but cannot assign the rest or resume.
    """
    if type(cycles) is not list or len(cycles) != 12:
        raise ValueError("twelve explicit positions required")
    seen = set()
    closed = False
    result = []
    for pos, cycle in enumerate(cycles, 1):
        if (type(cycle) is not dict or set(cycle) != {"position", "rows"}
                or not _positive(cycle["position"]) or cycle["position"] != pos):
            raise ValueError("position order")
        rows = cycle["rows"]
        if rows is None:
            closed = True
        elif type(rows) is not list:
            raise ValueError("unknown rows")
        block, offset = divmod(pos - 1, 4)
        arm = BLOCKS[block][offset]
        method, bps = CONDITIONS[arm]
        decisions = []
        selected = 0
        for slot, row in enumerate(rows or [], 1):
            if (type(row) is not dict or not set(row) <= KEYS
                    or not all(_positive(row.get(k)) for k in ("pool", "amount"))
                    or not all(type(row.get(k)) is bool for k in ("selected", "started"))
                    or (row.get("preflight") is not None and type(row["preflight"]) is not bool)
                    or (row.get("coin") is not None and not _positive(row["coin"]))):
                raise ValueError("malformed synthetic record")
            selected += int(row["selected"])
            if selected > 3:
                raise ValueError("more than three selected candidates")
            coin = row.get("coin")
            stated = row.get("slot")
            if stated is not None and not _positive(stated):
                raise ValueError("slot must be a positive integer or unknown")
            if closed:
                reason = "unresolved"
            elif stated != slot:
                reason = "unknown_slot"
                closed = True
            elif coin is None:
                reason = "unknown_identity"
                closed = True
            elif coin in seen:
                reason = "repeat"
            else:
                # A previously seen coin cannot become new by changing its
                # amount, pool, availability, preflight result or assigned arm.
                seen.add(coin)
                if not row["selected"]:
                    reason = "not_selected"
                elif row.get("preflight") is None:
                    reason = "preflight_unknown"
                elif not row["preflight"]:
                    reason = "preflight_blocked"
                elif row["started"]:
                    reason = "already_started"
                else:
                    reason = "assigned"
            decisions.append(dict(slot=stated, coin=coin, pool=row["pool"],
                                  amount=row["amount"], state=reason))
        active = any(row["state"] == "assigned" for row in decisions)
        state = "unresolved" if closed else "assigned" if active else "skipped"
        result.append(dict(position=pos, block=block+1, arm=arm, method=method,
                           bps=bps, state=state, rows=decisions))
    return result


def _trial():
    return [dict(position=i, rows=[dict(slot=1, coin=i, pool=100+i, amount=amount,
                 selected=True, preflight=True, started=False)])
            for i, amount in enumerate((500000, 750000, 820000) * 4, 1)]


def _refusal_matches(position, row, attempts):
    """One single original attempt for this refused candidate, with no fallback."""
    return row["state"] == "assigned" and attempts == [
        (position["method"], position["bps"], row["amount"], "refused")]


def proof():
    checks = 0

    def require(ok, name):
        nonlocal checks
        if not ok:
            raise ValueError(name)
        checks += 1

    baseline = schedule(_trial())
    for pos, (decision, arm) in enumerate(zip(baseline, "ABBABAABABBA", strict=True), 1):
        require((decision["position"], decision["block"], decision["arm"]) ==
                (pos, (pos-1)//4 + 1, arm), "frozen position")
        require((decision["method"], decision["bps"]) ==
                (("order", 74) if arm == "A" else ("build", 75)), "assigned method")
        require(decision["rows"][0]["amount"] == (500000, 750000, 820000)[(pos-1)%3],
                "original size")
    for index in range(12):
        test = _trial()
        test[index]["rows"] = []
        result = schedule(test)
        require(result[index]["state"] == "skipped" and result[index+1:] == baseline[index+1:],
                "empty position must not shift the schedule")
        for missing in ("cycle", "identity", "slot", "wrong_slot"):
            test = _trial()
            if missing == "cycle":
                test[index]["rows"] = None
            elif missing == "identity":
                test[index]["rows"][0]["coin"] = None
            elif missing == "slot":
                del test[index]["rows"][0]["slot"]
            else:
                test[index]["rows"][0]["slot"] = 2
            result = schedule(test)
            require(result[:index] == baseline[:index], "future changed earlier allocations")
            require(len(result) == 12 and all(x["state"] == "unresolved" for x in result[index:])
                    and [x["arm"] for x in result] == list("ABBABAABABBA"), "substituted after gap")
    for field, value, reason in (("selected", False, "not_selected"),
                                 ("preflight", None, "preflight_unknown"),
                                 ("preflight", False, "preflight_blocked"),
                                 ("started", True, "already_started")):
        test = _trial()
        test[0]["rows"][0][field] = value
        test[1]["rows"][0]["coin"] = 1
        result = schedule(test)
        require(result[0]["rows"][0]["state"] == reason and
                result[1]["rows"][0]["state"] == "repeat", "replacement after prior rejection")

    # Position 2 is B. Repeating the skipped A coin on a different pool and
    # size must not take a fresh slot. A distinct next coin stays in slot 2.
    sample = _trial()
    sample[0]["rows"][0]["preflight"] = False
    sample[1]["rows"].insert(0, dict(sample[1]["rows"][0], coin=1, pool=199))
    sample[1]["rows"][1]["slot"] = 2
    b = schedule(sample)[1]
    require([(x["slot"], x["state"]) for x in b["rows"]] == [(1, "repeat"), (2, "assigned")],
            "original selected order")
    refused = [("build", 75, 750000, "refused")]
    require(_refusal_matches(b, b["rows"][1], refused), "single refusal")
    for fallback in (("order", 74, 750000, "observed"), ("build", 75, 750000, "observed"),
                     ("build", 75, 500000, "observed")):
        require(not _refusal_matches(b, b["rows"][1], refused + [fallback]), "later attempt")
    sample[1]["rows"][1]["started"] = True
    require(schedule(sample)[1]["rows"][1]["state"] == "already_started", "late B switch")
    sample[1]["rows"][0]["coin"] = None
    require(schedule(sample)[1]["rows"][1]["state"] == "unresolved", "identity hole in cycle")
    a = baseline[0]
    original = [("order", 74, 500000, "refused")]
    require(_refusal_matches(a, a["rows"][0], original), "original refusal")
    require(not _refusal_matches(a, a["rows"][0],
                                original + [("build", 75, 500000, "observed")]),
            "an Order refusal cannot start Build")
    withheld = _trial()
    del withheld[1]["rows"][0]["preflight"]
    require(schedule(withheld)[1]["rows"][0]["state"] == "preflight_unknown",
            "absent preflight was inferred")
    test = _trial()
    first = test[0]["rows"][0]
    test[0]["rows"].extend([dict(first, slot=2, coin=None), dict(first, slot=3, coin=21)])
    partial = schedule(test)[0]
    require(partial["state"] == "unresolved" and [r["state"] for r in partial["rows"]] ==
            ["assigned", "unknown_identity", "unresolved"], "retain prior assignments")
    test[0]["rows"][1]["coin"] = 1
    require([r["state"] for r in schedule(test)[0]["rows"]] ==
            ["assigned", "repeat", "assigned"], "same-cycle repeat")
    del test[0]["rows"][1]["slot"]
    partial = schedule(test)[0]
    require(partial["rows"][1]["slot"] is None and partial["state"] == "unresolved"
            and partial["rows"][0]["state"] == "assigned", "do not infer missing slot")
    test[0]["rows"][1]["slot"] = 2
    test[0]["rows"].append(dict(first, slot=4, coin=22))
    try:
        schedule(test)
    except ValueError:
        require(True, "three-candidate cap")
    else:
        raise ValueError("fourth selected candidate accepted")
    for field, value in (("slot", True), ("coin", True), ("amount", 500000.0), ("started", 0)):
        invalid = _trial()
        invalid[0]["rows"][0][field] = value
        try:
            schedule(invalid)
        except ValueError:
            require(True, "rejected malformed row")
        else:
            raise ValueError("accepted malformed " + field)
    return {
        "checks": checks,
        "blocks": list(BLOCKS),
        "counterexample": "A coin blocked at 50 cents in position 1 returns at 75 cents on another pool in position 2. It remains a repeat. A later distinct coin retains its own slot and amount.",
        "decision": "Assign by position before outcomes. An empty known cycle consumes its position. A missing cycle or unknown prior coin keeps all later positions unresolved.",
        "disproof": "A refused Build attempt cannot be replaced with Order, another Build, or a different size.",
        "limits": "Synthetic scheduling only. The caller supplies original order, candidate membership, preflight and request history. No release or collection.",
    }
