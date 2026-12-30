"""Queue capacity only. Integer milliseconds, one client, synthetic costs, no I/O."""

GAP, CAP, REQUEST, PAIR, AGE = 2125, 20000, 4500, 12000, 60000


def simulate(n, cost, *, individual=False, gap=GAP, prior_due=0, queued=0,
             valid_until=90000, final_work=0, refuse=0, review_delay=0):
    """One locked pair per selected row. Clock zero precedes queueing."""
    if (n not in (1, 2, 3) or gap < 2100 or cost <= 0
            or any(type(i) is not int or i < 0 for i in
                   (n, cost, gap, prior_due, queued, valid_until, final_work, refuse, review_delay))):
        raise ValueError("invalid synthetic inputs")
    now, due = min(queued, CAP), prior_due
    calls, rows = [], []
    for i in range(n):
        # The first task always pays initial queueing. Only the counterfactual
        # starts a new deadline when a later task receives its turn.
        deadline = now + CAP if individual and i else CAP
        starts = []
        status = "complete"
        for side in ("entry", "exit"):
            now = min(max(now, due), deadline)
            if now >= deadline:
                status = side + " deadline"
                break
            if now > valid_until:
                status = "evidence expired"
                break
            starts.append(now)
            calls.append(now)
            due = now + gap
            now += min(cost, REQUEST, deadline - now)
            if now >= deadline:
                status = side + " deadline"
                break
            if cost >= REQUEST:
                status = side + " request timeout"
                break
            if len(calls) == refuse:
                status = side + " refusal"
                break
            if side == "exit":
                now = min(deadline, now + final_work)
            if now >= deadline:
                status = side + " deadline"
                break
            if now > valid_until:
                status = "evidence expired"
                break
            if now - starts[0] > PAIR:
                status = "pair expired"
                break
        rows.append(dict(slot=i+1, start_ms=starts, end_ms=now, deadline_ms=deadline,
                         status=status, within_cycle=(status == "complete" and now < CAP)))
    review = now + review_delay
    for row in rows:
        row["current_at_review"] = (row["status"] == "complete" and review <= valid_until
                                    and review - row["start_ms"][0] <= AGE)
    assert len(calls) <= 2*n and all(b-a >= gap for a,b in zip(calls, calls[1:]))
    return dict(elapsed_ms=now, review_ms=review, starts_ms=calls, rows=rows,
                completed=sum(r["status"] == "complete" for r in rows),
                within_cycle=sum(r["within_cycle"] for r in rows),
                current_in_time=sum(r["current_at_review"] and r["within_cycle"] for r in rows))


def run():
    if not __debug__:
        raise RuntimeError("assertions required")
    traces = {}
    for name, cost in (("fast", 100), ("slow", 3500)):
        traces[name] = {key: [simulate(n, cost, individual=policy) for n in (1, 2, 3)]
                        for key, policy in (("shared", False), ("individual", True))}
    for policy in ("shared", "individual"):
        fast, slow = traces["fast"][policy], traces["slow"][policy]
        assert [x["elapsed_ms"] for x in fast] == [2225, 6475, 10725]
        assert [x["within_cycle"] for x in fast] == [1, 2, 3]
        assert [x["within_cycle"] for x in slow] == [1, 2, 2]
        assert slow[-1]["starts_ms"] == [0, 3500, 7000, 10500, 14000, 17500]
    assert traces["slow"]["shared"][-1]["completed"] == 2
    assert traces["slow"]["individual"][-1]["completed"] == 3
    assert traces["slow"]["individual"][-1]["elapsed_ms"] == 21000
    b = {f"queued_{q}": simulate(3, 3000, queued=q) for q in (1999, 2000, 2001)}
    assert [x["within_cycle"] for x in b.values()] == [3, 2, 2]
    b.update(prior_due=simulate(3, 3000, prior_due=2000),
             old_gap=simulate(3, 100, gap=2100), no_time=simulate(3, 100, queued=CAP),
             request_limit=simulate(1, REQUEST), refused=simulate(1, 100, refuse=1),
             pair_edge=simulate(1, 100, final_work=9775),
             pair_over=simulate(1, 100, final_work=9776),
             clock_edge=simulate(1, 100, review_delay=57775),
             clock_over=simulate(1, 100, review_delay=57776),
             aged=simulate(3, 3500, individual=True, valid_until=CAP))
    assert b["prior_due"]["within_cycle"] == 2 and b["old_gap"]["elapsed_ms"] == 10600
    assert not b["no_time"]["starts_ms"]
    for key in ("request_limit", "refused"):
        assert b[key]["starts_ms"] == [0] and not b[key]["completed"]
    assert b["pair_edge"]["elapsed_ms"] == PAIR and b["pair_edge"]["completed"] == 1
    assert b["pair_over"]["rows"][0]["status"] == "pair expired"
    assert b["clock_edge"]["current_in_time"] == 1 and b["clock_over"]["current_in_time"] == 0
    assert b["aged"]["rows"][2]["status"] == "evidence expired" and not b["aged"]["current_in_time"]
    return dict(gap_ms=GAP, cap_ms=CAP, traces=traces, boundary=b)
