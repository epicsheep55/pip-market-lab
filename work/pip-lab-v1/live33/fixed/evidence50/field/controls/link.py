"""Synthetic integration challenges. Pass the public report function, never a field file."""
from copy import deepcopy


def _trial():
    def row(slot, coin, amount, method=None, *, started=False, refusal="entry_refused"):
        attempt = None if method is None else dict(
            method=method, bps=74 if method == "order" else 75, amount=amount,
            event=refusal, reason="synthetic_refusal")
        return dict(slot=slot, coin=coin, pool=100+10*(coin or 99)+slot, amount=amount, selected=True,
                    preflight=True, started=started, attempt=attempt)

    start = 1_700_000_000_000_000
    cycles = [dict(position=i+1, screen_us=start+i*60_000_000,
                   review_us=start+i*60_000_000+10_000_000, rows=[]) for i in range(12)]
    cycles[0]["rows"] = [row(1, 1, 500000, "order"), row(2, 2, 750000),
                         row(3, 3, 820000, "order", refusal="sale_refused")]
    cycles[1]["rows"] = [row(1, 2, 820000), row(2, 1, 750000), row(3, 4, 500000, started=True)]
    cycles[2]["rows"] = [row(1, 5, 500000, "build")]
    # Position 4 is a known empty. Position 6 has one known decision before a gap.
    cycles[4]["rows"] = [row(1, 6, 750000)]
    cycles[5]["rows"] = [row(1, 7, 820000, "order"), row(2, None, 500000), row(3, 8, 500000)]
    cycles[6]["rows"] = [row(1, 9, 750000)]
    cycles[7].update(screen_us=None, review_us=None, rows=None)
    return dict(start_us=start, until_us=start+1_800_000_000, cycles=cycles)


def proof(report):
    checks = 0

    def require(ok, label):
        nonlocal checks
        if not ok:
            raise ValueError(label)
        checks += 1

    def read(trial):
        snapshot = deepcopy(trial)
        result = report(trial)
        require(snapshot == trial, "mutation")
        require(result["market"] == [1, 4] and result["fresh_sales"] == [0, 100]
                and result["credit_added"] == result["verified_trades"] == 0
                and not result["market_reviewed"] and not result["live_authority"], "credit")
        return result

    result = read(_trial())
    positions = [p for r in result["rounds"] for p in r["positions"]]
    require(len(positions) == 12 and [p["position"] for p in positions] == list(range(1, 13)),
            "positions compressed")
    require(positions[0]["rows"] == {"assigned": 3}, "three assigned amounts")
    require(positions[1]["rows"] == {"repeat": 2, "already_started": 1},
            "repeated or previously started row admitted")
    require(positions[3]["empty"] and not positions[3]["missing"]
            and positions[4]["arm"] == "B", "empty position displaced an allocation")
    require(positions[5]["rows"] == {"assigned": 1, "unknown_identity": 1, "unresolved": 1}
            and positions[7]["missing"] and not positions[7]["empty"]
            and result["unresolved_positions"] == list(range(6, 13)), "prefix not conserved")
    expected = {
        (1, "A", 500000): (1, 1, "failure"), (1, "A", 750000): (1, 2, "missing"),
        (1, "A", 820000): (1, 3, "failure"), (1, "B", 500000): (3, 1, "failure"),
        (2, "B", 750000): (5, 1, "missing"), (2, "A", 820000): (6, 1, "failure"),
    }
    observed = {}
    for block in result["rounds"]:
        for g in block["groups"]:
            key = block["round"], g["arm"], g["amount"]
            if not g["assigned"]:
                require(g["availability"] is None and not g["decisions"], "fabricated ratio")
                continue
            require(key not in observed and g["assigned"] == len(g["decisions"]) == 1
                    and g["availability"] == [0, 1], "denominator changed")
            item = g["decisions"][0]
            require(item["first_code"] == (None if item["status"] == "missing"
                                          else "synthetic_refusal"), "lost first refusal")
            observed[key] = item["position"], item["slot"], item["status"]
    require(observed == expected and result["assigned"] == 6 and not result["breaches"],
            "missing, repeated or skipped cases changed the denominator")
    for slot in (1, 2, 3):
        changed = _trial()
        row = changed["cycles"][1]["rows"][slot-1]
        row["attempt"] = dict(method="build", bps=75, amount=row["amount"],
                              event="entry_refused", reason="substitution")
        try:
            report(changed)
        except ValueError:
            require(True, "unassigned attempt refused")
        else:
            raise ValueError("replacement attempt silently counted")
    for slot in (1, 2):
        changed = _trial()
        row = changed["cycles"][0]["rows"][slot-1]
        row["attempt"] = dict(method="build", bps=75, amount=row["amount"],
                              event="entry_refused", reason="wrong_method")
        crossed = read(changed)
        require(crossed["breaches"] == [dict(position=1, slot=slot, reason="substitution")]
                and crossed["assigned"] == 6, "cross-over escaped")
        own = next(g for g in crossed["rounds"][0]["groups"]
                   if g["amount"] == row["amount"] and g["arm"] == "A")
        require(own["availability"] == [0, 1] and own["decisions"][0]["status"] == "failure"
                and own["decisions"][0]["reason"] == "substitution", "cross-over shifted arm")
    return {
        "checks": checks,
        "assigned": 6,
        "missing_responses": 2,
        "decision": "Six original assignments retain their exact amount, position and arm. Two missing responses stay in the denominators.",
        "disproof": "A repeated coin on a different pool or amount cannot replace a refusal or missing result. A method change stays a failure of the original assignment.",
        "limits": "Synthetic inputs only. The single reported attempt cannot reveal a suppressed earlier attempt.",
    }
