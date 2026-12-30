"""Supplemental monotonic interval checks, independent of job order and CPU accounting."""


def _require(ok, label):
    if not ok:
        raise ValueError(label)


def proof(receipt):
    """Partition elapsed time by the exact set of jobs active between endpoints."""
    _require(type(receipt) is dict, "receipt")
    jobs, n = receipt.get("jobs"), receipt.get("worker_count")
    _require(type(n) is int and n in (9, 10) and type(jobs) is list and len(jobs) == n, "count")
    spans, ids, coincident = {}, set(), {}
    for job in jobs:
        _require(type(job) is dict, "job")
        name, pid = job.get("name"), job.get("pid")
        _require(type(name) is str and name.strip() == name and name and name not in spans, "name")
        _require(type(pid) is int and pid > 0 and pid not in ids, "pid")
        ids.add(pid)
        left, right = job.get("began_ns"), job.get("finished_ns")
        _require(type(left) is type(right) is int and 0 <= left < right < 2**63, "interval")
        spans[name] = (left, right)
        coincident.setdefault((left, right), []).append(name)

    # Reconstruct each slab directly, without trusting list order or a running count.
    endpoints = sorted({point for span in spans.values() for point in span})
    elapsed = [0] * (n + 1)
    gain = dict.fromkeys(sorted(spans), 0)
    for start, stop in zip(endpoints, endpoints[1:]):
        active = {k for k, (left, right) in spans.items() if left <= start and stop <= right}
        elapsed[len(active)] += stop - start
        if len(active) == n - 1:
            omitted, = spans.keys() - active
            gain[omitted] += stop - start
    last = max(a for a, b in spans.values())
    first_end = min(b for a, b in spans.values())
    common = elapsed[n]
    _require(sum(elapsed) == endpoints[-1] - endpoints[0] and
             common == max(0, first_end - last), "elapsed partition")
    for omitted in spans:
        others = [span for k, span in spans.items() if k != omitted]
        width = min(b for a, b in others) - max(a for a, b in others)
        _require(common + gain[omitted] == max(0, width), "subset width")
    shown = receipt.get("simultaneous_window_ms")
    _require(receipt.get("all_overlapped") is (common > 0)
             and type(shown) in (int, float) and shown == round(common / 1e6, 3), "overlap claim")
    return dict(workers=n, peak=max(k for k, ns in enumerate(elapsed) if ns),
                common_ns=common, signed_margin_ns=first_end - last, all_overlapped=common > 0,
                start_spread_ns=last - endpoints[0],
                first_starters=sorted(k for k, (a, b) in spans.items() if a == endpoints[0]),
                last_entrants=sorted(k for k, (a, b) in spans.items() if a == last),
                earliest_leavers=sorted(k for k, (a, b) in spans.items() if b == first_end),
                elapsed_by_active_count_ns=elapsed, leave_one_out_gain_ns=gain,
                best_fixed_subset_ns=common + max(gain.values()),
                duplicate_timings=sorted(sorted(g) for g in coincident.values() if len(g) > 1),
                scope="Elapsed time only. Subset widths omit one job. Neither measure shows CPU usage.")


def tests():
    """Invented intervals, no file or clock access. Expected widths fixed independently."""
    passed = []

    def packet(spans, ns):
        return dict(worker_count=len(spans), all_overlapped=ns > 0,
                    simultaneous_window_ms=round(ns / 1e6, 3),
                    jobs=[dict(name=f"j{i}", pid=100 + i, began_ns=a, finished_ns=b)
                          for i, (a, b) in enumerate(spans)])

    def verify(label, packet, **expected):
        result = proof(packet)
        if any(result[k] != value for k, value in expected.items()):
            raise AssertionError(label)
        passed.append(label)
        return result

    def reject(label, packet):
        try:
            proof(packet)
        except ValueError:
            passed.append(label)
        else:
            raise AssertionError(label)

    nine = [(i, 90 + i) for i in range(9)]
    verify("nine", packet(nine, 82), common_ns=82, peak=9, start_spread_ns=8)
    for a, label in ((120, "shifted"), (90, "touching")):
        outside = packet(nine + [(a, 140)], 0)
        verify(label, outside, common_ns=0, signed_margin_ns=90-a, peak=9,
               all_overlapped=False, best_fixed_subset_ns=82)
        reject(label + "_claimed_all", dict(outside, all_overlapped=True))
    verify("one_ns", packet(nine + [(89, 140)], 1), common_ns=1, peak=10)
    early_tenth = packet(nine + [(2, 40)], 32)
    verify("unexpected_last", early_tenth, first_starters=["j0"], last_entrants=["j8"],
           earliest_leavers=["j9"], common_ns=32, best_fixed_subset_ns=82)
    verify("equal_endpoints", packet(nine + [nine[8]], 82),
           duplicate_timings=[["j8", "j9"]], last_entrants=["j8", "j9"], peak=10)
    # Nine are present throughout but which nine changes at 50. No fixed
    # group of nine covers the 100 ns, and all ten never overlap.
    switch = [(0, 100)] * 8 + [(0, 50), (50, 100)]
    verify("changing_nine", packet(switch, 0), common_ns=0, peak=9,
           elapsed_by_active_count_ns=[0] * 9 + [100, 0], best_fixed_subset_ns=50)
    reject("changing_nine_claim_all", packet(switch, 100))
    for name, edit in (("pid_reuse", {"pid": 100}), ("name_reuse", {"name": "j0"}),
                       ("zero_length", {"finished_ns": 2}), ("boolean_start", {"began_ns": True})):
        modified = packet(nine + [(2, 40)], 32)
        modified["jobs"][-1].update(edit)
        reject(name, modified)
    reject("wrong_width", dict(early_tenth, simultaneous_window_ms=0.001))
    reject("missing_tenth", dict(early_tenth, jobs=early_tenth["jobs"][:-1]))
    reject("eight_jobs", packet(nine[:8], 83))
    reject("eleven_jobs", packet(nine + [(5, 50), (4, 51)], 42))
    return dict(checks=len(passed), passed=passed)
