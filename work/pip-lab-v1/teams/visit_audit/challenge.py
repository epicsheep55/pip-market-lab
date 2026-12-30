"""Synthetic audit. Only named pure functions from the locked research code are exercised."""
import ast
import collections
from collections import Counter, defaultdict
from copy import deepcopy
import hashlib
import itertools
import json
import math
from pathlib import Path
import re
from runpy import run_path
import sys
from types import SimpleNamespace

HERE = Path(__file__).resolve().parent
PUBLIC = HERE.parents[3] / "outputs" / "crypto_consensus"
w = SimpleNamespace(**run_path(str(HERE / "windows.py")))
assert __debug__ and sys.version_info[:2] == (3, 12)
SOURCE = {}


def raw(file):
    name = PUBLIC / file
    assert name == name.resolve() and name.suffix == ".py"
    b = name.read_bytes()
    SOURCE[file] = w.sha(b)
    return b.decode("utf-8-sig")


def value(tree, name):
    node, = [t.value for t in tree.body if isinstance(t, ast.Assign)
             and isinstance(t.targets[0], ast.Name) and t.targets[0].id == name]
    return ast.literal_eval(node.args[0] if isinstance(node, ast.Call) else node)


def official():
    # Inspect public app *text* only. No app module or app function is executed.
    models = ast.parse(raw("core/models.py"))
    roster = tuple(value(models, "ROLE_NAMES"))
    vetoes = value(models, "VETOES")
    threshold = value(models, "APPROVALS")
    code = raw("agents/strength.py")
    market = ast.parse(code)
    mandatory = set(value(market, "REQUIRED"))
    version = value(market, "MARKET")
    words = {}
    for func in market.body:
        if not isinstance(func, ast.FunctionDef) or func.name not in {"holders", "stability", "strength"}:
            continue
        role = value(func, "name")
        match, = [n.args[1].value for n in ast.walk(func)
                  if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id == "missing"
                  and isinstance(n.args[1], ast.Constant) and n.args[1].value.startswith("Need three")]
        words[role] = match
    for expr in ["fresh(p.at, ctx.now, 30)", "fresh(p.observed_at, ctx.now, 90)",
                 "fresh(p.audit_at, ctx.now, 120)", "fresh(moment, p.at, 120)",
                 "fresh(moment, stamp, 3600)", "stamp - min(by) < 600",
                 "300 <= end - t <= 600", "300 <= middle - s <= 600",
                 "if not by or not all(number(v, 1e-20, 1e16) for row in by.values() for v in row)",
                 "a < b < c", 'a * Decimal("1.01") <= c <= a * Decimal("1.12")',
                 "floor >= .95", 'Decimal(".50")', 'Decimal(".25")']:
        assert expr in code, expr
    for path, anchors in {
        "core/voting_engine.py": ["yes >= APPROVALS and not vetoes and not errors", "elif name in seen:",
                                  "qualified(d) and usable(ctx) and market.flagged is False"],
        "agents/common.py": ["return vote(agent, False, 0, reason)", "0 <= now - stamp <= limit"],
        "core/market_history.py": ["SPAN = 3600", "required(key not in seen)", 'row.get("reference_only") is not False',
                                   'row["cycle"] < cycle and row["at"] < at', 'fresh(at, scan["at"], 30)'],
        "core/pipeline.py": ["qualified(decision) and market_session(current)", 'current.get("armed") is True',
                             "self.warning_ready", "not self.workers.ready()"],
    }.items():
        text = raw(path)
        assert all(a in text for a in anchors)
    return roster, vetoes, threshold, mandatory, version, words


def isolate(file, functions, bindings, scope):
    # The research reader, paths, main routine and file writers are never loaded.
    module = ast.parse(w.read(file))
    nodes = []
    for item in module.body:
        if isinstance(item, ast.FunctionDef) and item.name in functions:
            nodes.append(item)
        if isinstance(item, ast.Assign) and isinstance(item.targets[0], ast.Name) and item.targets[0].id in bindings:
            nodes.append(item)
    assert len(nodes) == len(functions) + len(bindings)
    exec(compile(ast.Module(nodes, []), file, "exec"), scope)
    return SimpleNamespace(**scope)


def locked():
    w.frozen()
    r = isolate("review.py", set("strict num enc sha unique_pairs decode point parse fresh marks observe roll aggregate".split()),
                set("VERSION NAMES VETOES MINIMUM WAIT MAPPING".split()),
                dict(re=re, math=math, json=json, collections=collections, hashlib=hashlib))
    c = isolate("causes.py", {"valid", "diagnose", "assess"}, set(),
                dict(r=r, Counter=Counter, defaultdict=defaultdict, MINIMUM=r.MINIMUM))
    return r, c


def fingerprint(obj):
    return hashlib.sha256(json.dumps(obj, separators=(",", ":"), sort_keys=True, allow_nan=False).encode()).hexdigest()


def projection(v, t):
    e = v["evidence"]
    return dict(pool=[e[k] for k in ("mint", "pair", "quote_mint", "dex_id", "token_program")],
                cycle=v["cycle"], at=t, observed_at=e["observed_at"], price=e["price"], depth=e["liquidity_usd"],
                audit_at=e["audit_at"], top=e["top10_pct"], largest=e["largest_pct"],
                mint_disabled=e["mint_disabled"], freeze_disabled=e["freeze_disabled"], safe=e["contract_safe"])


def seal(v, previous=(), flagged=False):
    v["evidence_hash"] = fingerprint(v["evidence"])
    previous = [projection(q, q["at"]) for q in previous]
    h = dict(current=projection(v, v["market_at"]), previous=previous, verified=True, flagged=flagged)
    v["market_hash"] = fingerprint(dict(version=VERSION, history=h))
    return v


def row(t=7200, yes=None, waits=None, prior=(), order=None, lapse=0, **inputs):
    if yes is None:
        yes = STABLE
    if waits is None:
        waits = set(WORDS) - yes
    e = dict(price=1.0, observed_at=t, audit_at=t, mint="fixture", symbol="fixture", pair="pool",
             quote_mint="quote", dex_id="source", token_program="program", source="live", liquidity_usd=5000.0,
             top10_pct=20, largest_pct=3, mint_disabled=True, freeze_disabled=True, contract_safe=True)
    e.update(inputs)
    ballots = [dict(agent=k, vote="YES" if k in yes else "NO", reason=WORDS[k] if k in waits else "fixture",
                    confidence=0 if k in waits else 85) for k in reversed(ROSTER)]
    v = dict(at=t + lapse, market_at=t, cycle=order if order is not None else int(t), price=e["price"],
             source="live", mode="live", roster=VERSION, faults=[], reference_only=False,
             approved=False, event="skip", symbol=e["symbol"], mint=e["mint"], evidence=e, yes=len(yes),
             vetoes=[k for k in ROSTER if k in VETO and k not in yes], votes=ballots)
    return seal(v, prior)


def powerset(values):
    names = tuple(sorted(values))
    for k in range(len(names) + 1):
        yield from map(set, itertools.combinations(names, k))


def minimum_flips(yes, waiting):
    # Independent oracle. Try every possible subset of additions in ascending size.
    for addition in powerset(waiting):
        result = yes | addition
        if not REQUIRED - result and len(result - REQUIRED) >= LIMIT - len(REQUIRED):
            return len(addition)
    return None


def enumerate_votes():
    counts = Counter()
    minimums = Counter()
    all_rows = []
    for yes in powerset(ROSTER):
        counts["masks"] += 1
        clean = minimum_flips(yes, set()) == 0
        counts["actual_masks"] += clean
        if len(yes) == LIMIT:
            counts["exact_ten"] += 1
            counts["eligible_ten"] += clean
        for wait in powerset(set(WORDS) - yes):
            changes = minimum_flips(yes, wait)
            x = R.parse(row(yes=yes, waits=wait))
            assert x["yes"] == yes and x["waiting"] == wait
            f = R.observe(x, [])
            assert f["actual_pattern"] == clean
            assert f["timing_ceiling"] == (changes is not None)
            assert f["new_ceiling"] == bool(changes)
            assert f["both_veto_yes"] == (not VETO - yes)
            assert not f["stored_approvals"]
            if VETO - yes:
                assert not f["timing_ceiling"]
            if changes:
                minimums[changes] += 1
                assert len(yes) >= 7 and STABLE <= yes
            counts["reason_states"] += 1
            counts["actual_states"] += clean
            counts["optimistic_states"] += f["timing_ceiling"]
            counts["extra_states"] += f["new_ceiling"]
            all_rows.append((x, f))
    assert (counts["masks"], counts["actual_masks"], counts["exact_ten"], counts["eligible_ten"]) == (4096, 11, 66, 6)
    assert (counts["reason_states"], counts["actual_states"], counts["optimistic_states"], counts["extra_states"]) == (13824, 20, 58, 38)
    summary = R.roll(all_rows)
    assert summary["rows"] == 13824 and summary["actual_pattern"] == 20 and summary["new_ceiling"] == 38
    assert summary["waiting_all"] == 512 and summary["stored_approvals"] == 0
    assert all(n == 4608 for n in summary["waiting"].values())
    return dict(counts, minimum_changes_distribution=dict(minimums))


def refused(call):
    try:
        call()
    except (KeyError, TypeError, ValueError):
        return True
    return False


def invalid_rows():
    cases = {}
    for name, val in [("unknown", {"agent": "OTHER"}), ("boolean_confidence", {"confidence": True}),
                      ("duplicate", {"agent": ROSTER[0]}), ("blank", {"reason": " "}),
                      ("malformed", {"vote": True}), ("extra", {"extra": 0}),
                      ("oversize", {"reason": "x" * 513}), ("out_of_range", {"confidence": -1})]:
        v = row()
        v["votes"][0].update(val)
        cases[name] = v
    for name, val in [("cycle", False), ("yes", 8), ("faults", ["fault"]), ("reference_only", True),
                      ("mode", "mock"), ("source", "mock"), ("roster", "mock"), ("event", "approval"),
                      ("evidence_hash", "0" * 64), ("market_hash", "broken"), ("vetoes", ["RUG_GUARD"]),
                      ("market_at", 7201), ("at", 7199), ("approved", 0), ("votes", row()["votes"][1:])]:
        cases[name] = dict(row(), **{name: val})
    cases["false_approval"] = dict(row(), approved=True, event="approval")
    cases["zero_price"] = row(price=0)
    cases["boolean_price"] = row(price=True)
    cases["identity"] = row(pair="")
    cases["different_symbol"] = dict(row(), symbol="different")
    assert all(refused(lambda d=v: R.parse(d)) for v in cases.values())
    assert refused(lambda: R.decode(b'{"yes":1,"yes":2}'))
    for role, word in WORDS.items():
        v = row()
        ballot, = [q for q in v["votes"] if q["agent"] == role]
        ballot["reason"] = word + " "
        assert role not in R.parse(v)["waiting"]
        ballot["reason"] = word
        ballot["confidence"] = 99
        assert role in R.parse(v)["waiting"]
        assert role not in R.parse(row(yes=STABLE | {role}, waits=set(WORDS)))["waiting"]
    return {"malformed_rejected": len(cases) + 1, "exact_negative_label_checks": 3,
            "nonzero_confidence_exact_wait_labels_accepted": 3}


def summary(rows, start=7000, end=7400):
    return R.aggregate([R.parse(q) for q in rows], Counter(), start, end)


def counts(rows, start=7000, end=7400):
    return C.assess([R.parse(q) for q in rows], start, end)["all"]["counts"]


def history_tests():
    a, b = row(6600), row(6900)
    now = row(prior=[a, b])
    good = summary([now, b, a])
    assert good["all"]["rows"] == good["all"]["times_present"] == 1
    assert (good["all"]["timing_ceiling"], good["all"]["actual_pattern"], good["all"]["stored_approvals"]) == (1, 0, 0)
    assert counts([now, b, a])["additional_narrow"] == 0
    bad = summary([now, b, row(6600, price=1.1)])["all"]
    assert (bad["history_consistent"], bad["times_present"], bad["timing_ceiling"]) == (0, 0, 1)
    assert not counts([now, b])["additional_narrow"]
    assert summary([row(6600, pair="another"), b, now])["all"]["history_consistent"] == 0
    assert summary([a, b, dict(now, roster="flip12-v1")])["all"]["rows"] == 0
    assert summary([dict(a, roster="flip12-v1"), b, now])["all"]["times_present"] == 1
    wrong_order = row(6900, order=6599)
    assert not summary([a, wrong_order, row(prior=[a, wrong_order])])["all"]["history_consistent"]
    for first in (3599, 3600, 3601):
        q = row(first)
        case = summary([q, row(prior=[q])])["all"]
        assert case["history_consistent"] == int(first >= 3600)
    assert summary([row(6600, lapse=1), b, row(prior=[row(6600, lapse=1), b])])["all"]["times_present"] == 1
    seek = [row(6999), row(7000), row(7100, lapse=.1), row(7240, lapse=.9), row(7399), row(7400)]
    edge = summary(seek)
    assert (edge["all"]["rows"], edge["largest_absence_seconds"]) == (4, 159)
    assert summary([])["largest_absence_seconds"] == 400
    overlap = summary([row(7200), row(7200, pair="another"), row(7200, mint="other")])
    assert (overlap["excluded"]["duplicate"], overlap["all"]["rows"]) == (2, 1)
    assert not summary([a, b, now, deepcopy(now)])["all"]["rows"]
    assert not summary([a, b, now, dict(now, roster="flip12-v1")])["all"]["rows"]
    # An invalid duplicate is dropped before aggregate sees it. No source file is opened.
    malformed = dict(now, yes=0)
    accepted = [q for q in [a, b, now, malformed] if not refused(lambda q=q: R.parse(q))]
    assert summary(accepted)["all"]["rows"] == 1
    assert summary([row(7399), row(7400, order=7399)])["all"]["rows"] == 0
    # Actual source truncates to t < b. Adjacent windows need not treat both copies identically.
    assert summary([row(7399)])["all"]["rows"] == 1
    assert summary([row(7399), row(7400, order=7399)], 7400, 7800)["all"]["rows"] == 0
    return {"half_open_included": 4, "largest_gap_seconds": 159, "empty_gap_seconds": 400,
            "verified_full_timing": 1, "altered_history_timing": 0, "altered_history_optimistic": 1,
            "same_cycle_same_asset_dropped": 2, "malformed_duplicate_surviving_row": 1,
            "out_of_window_duplicate_earlier_survivor": 1}


def timing_tests():
    def data(*rows):
        return [R.parse(q)["cur"] for q in rows]

    def explanation(role, *rows):
        return C.diagnose(role, data(*rows))

    def one_result(role, expected, *rows):
        got = explanation(role, *rows)
        assert got == expected, (role, got, expected)

    # Independent spacing oracle. Enumerate chronological triples ending at the last observation.
    grid = (0, 1, 120, 299, 300, 300.01, 450, 599, 600, 600.01, 601, 900, 1800, 3600, 3601)
    combos = 0
    for x, y in itertools.product(grid, repeat=2):
        ts = (20000 - x - y, 20000 - y, 20000)
        pts = data(*(row(t, order=i + 1) for i, t in enumerate(ts)))
        three = len(set(ts)) == 3 and 600 <= 20000 - ts[0] <= 3600
        pair = 300 <= x <= 600 and 300 <= y <= 600
        assert R.marks(pts, False) == (three, pair)
        assert R.marks(pts, True) == (three, False)
        combos += 1
    start, mid, last = row(6600), row(6900), row(7200)
    gaps = [row(6540), row(6850), row(6900), row(7200)]
    assert R.marks(data(*gaps), False)[1]
    for age in (119.99, 120, 120.01, 121):
        q = row(6600 + age, observed_at=6600, audit_at=6600, order=1)
        assert R.marks(data(q, mid, last), False) == ((True, True) if age <= 120 else (False, False))
        assert R.marks(data(q, mid, last), True)[0] == (age <= 120)
    for k in WORDS:
        one_result(k, ("fewer_than_three", False), start, last)
        one_result(k, ("too_short", False), row(6601), mid, last)
        one_result(k, ("unexplained", False), start, mid, last)
        one_result(k, ("no_current", False), start, mid, row(7200, observed_at=7000, audit_at=7000))
        one_result(k, ("conflict", False), start, row(6620, observed_at=6600, audit_at=6600,
                   price=1.2, largest_pct=4), mid, last)
    # A stale copy of a timestamp can survive through the eligible earlier point.
    reused = row(7200, observed_at=7000, audit_at=7000)
    for k in WORDS:
        one_result(k, ("fewer_than_three", False), row(7000), reused)
    one_result(w.PRICE, ("no_pair", False), start, row(6901), last)
    one_result(w.POOL, ("invalid", True), row(6600, liquidity_usd=None), mid, last)
    one_result(w.POOL, ("fewer_than_three", True), row(6600, liquidity_usd=0), last)
    one_result(w.PRICE, ("unexplained", False), row(6600, liquidity_usd=None), mid, last)
    one_result(w.HOLDER, ("invalid", True), row(6600, top10_pct=3, largest_pct=4), mid, last)
    one_result(w.HOLDER, ("fewer_than_three", True), row(6600, contract_safe=False), last)
    one_result(w.PRICE, ("conflict", False), start, row(6620, observed_at=6600, price=1), mid, last)
    one_result(w.POOL, ("conflict", False), start, row(6620, observed_at=6600, liquidity_usd=5000), mid, last)
    misleading = row(7200, observed_at=7109)
    # The app checks 90 s current age at evaluation. Diagnostics only apply 120 s per mark.
    assert counts([misleading])["additional_narrow"] == 1
    flagged = row(7200, lapse=31)
    assert counts([flagged])["additional_narrow"] == 1
    clean = row()
    assert counts([clean])["additional_narrow"] == 1
    assert counts([row(liquidity_usd=None)])["additional_narrow"] == 0
    assert counts([row(top10_pct=None)])["additional_narrow"] == 0
    assert counts([dict(clean, market_hash="0" * 64)])["additional_narrow"] == 0
    nine = STABLE | w.FLOW
    other = row(yes=nine)
    assert minimum_flips(nine, set(WORDS)) == 1
    item = C.assess([R.parse(other)], 7000, 7400)["all"]
    assert item["new_bound_by_number_of_missing_roles"] == {3: 1}
    assert item["counts"]["additional_narrow"] == 1
    # Both holder and pool data unsuitable. Holder YES added to count by design only in wide bound.
    assert counts([row(yes=nine, freeze_disabled=False, liquidity_usd=None)])["additional_narrow"] == 0
    # A matching literal with an impossible missing-data confidence is still counted.
    altered = row()
    for ballot in altered["votes"]:
        if ballot["agent"] in WORDS:
            ballot["confidence"] = 97
    assert counts([altered])["additional_narrow"] == 1
    return {"spacing_grid": combos, "age_edges": 4, "optimistic_exact_wait_triplet": 1,
            "narrow_incomplete_depth_when_all_three_needed": 0, "narrow_unverified": 0,
            "narrow_despite_observation_91s_old": 1, "narrow_despite_31s_scan_lag": 1,
            "narrow_despite_nonzero_wait_confidence": 1, "stale_copy_with_same_prior_stamp": "fewer_than_three",
            "nine_yes_waits": 3, "nine_yes_minimum_flips": 1}


def narrow_oracle():
    # Cover every potential additional broad pattern and subsets made unavailable by bad values.
    scenarios = [
        ("all_values_complete", {}, set(WORDS)),
        ("no_depth", {"liquidity_usd": None}, {w.HOLDER, w.PRICE}),
        ("failed_authority", {"freeze_disabled": False}, {w.POOL, w.PRICE}),
        ("out_of_range_price", {"price": 1e18}, {w.HOLDER}),
        ("no_audit", {"audit_at": None}, {w.PRICE, w.POOL}),
        ("no_observation", {"observed_at": None}, {w.HOLDER}),
        ("nothing_usable", {"contract_safe": False, "price": 1e18}, set()),
    ]
    totals = Counter()
    cases = 0
    for optional in powerset(set(ROSTER) - STABLE):
        yes = optional | STABLE
        for waiting in powerset(set(WORDS) - yes):
            if not minimum_flips(yes, waiting):
                continue
            for name, data, eligible in scenarios:
                d = row(yes=yes, waits=waiting, **data)
                g = counts([d])
                expected = bool(minimum_flips(yes, waiting & eligible))
                assert (g["additional_optimistic"], g["additional_narrow"]) == (1, int(expected))
                totals[name] += expected
                cases += 1
    assert cases == 38 * len(scenarios)
    return {"synthetic_comparisons": cases, "additional_by_scenario": dict(totals)}


def simulated(index, raw_rows):
    a, b = w.PERIODS[index]
    parsed = [R.parse(q) for q in raw_rows]
    primary = dict(summary=R.aggregate(parsed, Counter(), a, b), pin=w.PIN)
    parts = C.assess(parsed, a, b)
    # Empty defaultdict keys get materialized by the study's final checks.
    for g in parts.values():
        g["counts"]
        for role in WORDS:
            g[role]
    secondary = dict(scope=w.CAUSE, period=index, window=fingerprint(primary), subsets=parts)
    return json.loads(json.dumps([primary, secondary]))


def test_checker():
    tests = 0
    for index, (start, _) in enumerate(w.PERIODS):
        rows = []
        for n, yes in enumerate(powerset(ROSTER)):
            v = row(start + 1 + n / 10, yes=yes, order=n + 1, mint=f"fixture-{n}")
            if yes == set(ROSTER):
                v.update(event="approval", approved=True)
            rows.append(v)
        for sample in ([], [rows[0]], [rows[-1]], rows):
            p, s = simulated(index, sample)
            w.inspect(p, index)
            w.inspect_details(s, p, fingerprint(p), index)
            tests += 1
    digest = fingerprint(p)
    mutations = 0
    for path, val in [
        (("summary", "start"), 0), (("summary", "largest_absence_seconds"), 0),
        (("summary", "all", "rows"), 0), (("summary", "all", "best_full"), None),
        (("summary", "all", "stored_approvals"), 80), (("summary", "all", "times_present"), True),
        (("summary", "all", "negative", w.HOLDER), 0), (("summary", "all", "histogram", 10), 0),
        (("summary", "seven", "waiting", w.POOL), 100000), (("summary", "all", "new_ceiling"), 200),
        (("summary", "all", "both_veto_yes"), 0), (("pin",), "altered"),
        (("summary", "mandatory_except_holder", "best"), 3),
    ]:
        q = deepcopy(p)
        slot = q
        for key in path[:-1]:
            slot = slot[key]
        slot[path[-1]] = val
        assert refused(lambda: w.inspect(q, index)), path
        mutations += 1
    for path, val in [
        (("window",), "wrong"), (("period",), True), (("scope",), "wrong"),
        (("subsets", "all", w.POOL, "invalid"), 1),
        (("subsets", "seven", "counts", "additional_narrow"), 0),
        (("subsets", "all", "any_incomplete_values", w.HOLDER), 25),
        (("subsets", "all", "new_bound_by_number_of_missing_roles", "3"), 0),
    ]:
        q = deepcopy(s)
        slot = q
        for key in path[:-1]:
            slot = slot[key]
        slot[path[-1]] = val
        assert refused(lambda: w.inspect_details(q, p, digest, index)), path
        mutations += 1
    return {"paired_synthetic_summaries_checked": tests, "deliberately_corrupted_summaries_rejected": mutations}


if __name__ == "__main__":
    ROSTER, VETO, LIMIT, REQUIRED, VERSION, WORDS = official()
    STABLE = REQUIRED - {w.HOLDER}
    R, C = locked()
    assert tuple(R.NAMES) == ROSTER and set(ROSTER) == w.ROLES and R.MINIMUM == REQUIRED
    assert R.WAIT == WORDS and set(WORDS) == w.WAIT and set(R.VETOES) == VETO == w.VETO
    assert R.VERSION == VERSION and STABLE == w.SEVEN and LIMIT == 10
    evidence = {"audit": "Synthetic fixtures only", "base": w.PIN, "companion": w.CAUSE,
                "sources": SOURCE, "ballots": enumerate_votes(), "rejections": invalid_rows(),
                "history": history_tests(), "timing": timing_tests(), "narrow": narrow_oracle(), "checker": test_checker()}
    print(json.dumps(evidence, indent=2, sort_keys=True))
