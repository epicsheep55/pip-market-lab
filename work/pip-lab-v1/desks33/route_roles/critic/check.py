"""Independent closed aggregate bounds and synthetic preservation checks. Standard library only."""
from collections import Counter
from hashlib import sha256
from itertools import product
import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[3]
STATES = ("held", "unknown", "supported")
SEAL = "b3498116d772e27379a5e3cd7e14abcb56c63dddc90169f883a4b87e7773b867"


def _all_states(intersect):
    # Set containment is the oracle. All four inputs are necessary, including prior state.
    counts = Counter()
    for states in product(STATES, repeat=4):
        expected = min(states, key=STATES.index)
        result = intersect(*states)
        assert type(result) is str and result == expected
        assert STATES.index(result) <= STATES.index(states[0])
        counts[result] += 1
    assert counts == {"held": 65, "unknown": 15, "supported": 1}
    invalid = 0
    for slot, bad in product(range(4), (False, None, 1, "", "Supported", "supported ",
                                      "supported\n", "unknown?", b"held", [], {})):
        values = ["held", "supported", "unknown", "supported"]
        values[slot] = bad
        try:
            intersect(*values)
        except ValueError:
            invalid += 1
        else:
            raise AssertionError(("unvalidated input", slot, type(bad).__name__))
    return dict(synthetic_states=dict(counts), malformed_states=invalid)


def _bound():
    """Vary hypothetical additional columns only. Never reconstruct actual rows."""
    paths = [ROOT / "day/Summary-14.json"]
    paths.extend(ROOT / (f"gate/window-{i}.json" if i < 5 else f"day/reviews-{i:02d}.json")
                 for i in range(14))
    raw = [path.read_bytes() for path in paths]
    assert sha256(b"".join(sha256(body).digest() for body in raw)).hexdigest() == SEAL
    summary, *windows = map(json.loads, raw)
    n = previous = numeric = empty = 0
    for w, saved in enumerate(windows):
        source = saved["counts"]
        totals = Counter(source["all"]["totals"])
        hist = summary["complete"]["windows"][w]["histogram"]
        assert totals["rows"] == sum(hist)
        assert totals["ten_plus"] == sum(hist[10:])
        assert totals["stored_approvals"] == Counter(
            source["mandatory_except_gate"]["totals"])["ten_plus"]
        assert 0 <= totals["stored_approvals"] <= totals["ten_plus"] <= totals["rows"]
        n += totals["rows"]
        numeric += totals["ten_plus"]
        previous += totals["stored_approvals"]
        empty += int(not totals["rows"])
    assert (n, numeric, previous, empty) == (5073, 12, 11, 5)
    # Both hypothetical endpoints leave every old field unchanged. A missing new
    # component withholds all 11. Three supportive components could preserve at most 11.
    return dict(windows=len(windows), empty=empty, rows=n, original_numeric=numeric,
                previous_approvals=previous, ineligible_for_upgrade=n-previous,
                identified_new_result=None, possible_intersection=[0, previous])


def _shift(mark, axis, delta):
    pair = list(mark)
    pair[axis] += delta
    return type(mark)(*pair) if hasattr(mark, "_fields") else tuple(pair)


def _probes(api, fixture):
    base = fixture(api)
    assess = api["assess"]
    records = Counter()
    original = repr(base)
    def evaluate(label, item):
        value = assess(item)
        assert value == assess(item), label
        assert value["approval"] is False and value["live_authority"] is False, label
        components = [value[k] for k in ("coverage", "unwind", "risk")]
        assert all(d["state"] in STATES for d in components), label
        states = [value["baseline"]] + [d["state"] for d in components]
        assert value["intersection"] == min(states, key=STATES.index), label
        assert (value["intersection"] == "supported") is (label == "control"), label
        records[value["intersection"]] += 1
        return value

    assert base.scope.amount == 600000 and base.scope.bps == 74
    assert base.rate == "1" and base.fees_micro == (20000, 20000)
    assert base.sale.minimum_raw == 610000
    assert 20 * (base.sale.minimum_raw - sum(base.fees_micro)) == 19 * base.scope.amount
    evaluate("control", base)
    for field in ("approved", "rug", "macro", "sniper", "exit", "chart", "full_fresh",
                  "source_age_checked"):
        for answer in (False, None):
            row = base._replace(baseline=base.baseline._replace(**{field: answer}))
            d = evaluate("prior " + field, row)
            assert d["baseline"] == ("held" if answer is False else "unknown"), field
    for changes in ({"yes": 9}, {"faults": 1}):
        row = base._replace(baseline=base.baseline._replace(**changes))
        assert evaluate("threshold or fault", row)["baseline"] == "held"
    assert evaluate("missing prior", base._replace(baseline=None))["baseline"] == "unknown"

    for field in ("macro_fresh", "migration", "issuer_clear", "no_adverse",
                  "portfolio_clear", "capacity"):
        for answer in (False, None):
            state = evaluate(field, base._replace(risk=base.risk._replace(**{field: answer})))
            assert state["risk"]["state"] == ("held" if answer is False else "unknown"), field
    for field, edge in (("btc", "-6"), ("sol", "-10"), ("volatility", "20")):
        bad = base.risk._replace(**{field: edge})
        assert evaluate(field, base._replace(risk=bad))["risk"]["state"] == "held", field

    missing = evaluate("missing sale", base._replace(sale=None))
    assert missing["coverage"]["state"] == "supported"
    assert missing["unwind"]["state"] == "unknown"
    refused = base._replace(entry=base.entry._replace(validated=False), sale=None,
                            baseline=base.baseline._replace(approved=False))
    waiting = evaluate("entry refused, no reverse", refused)
    assert waiting["unwind"]["state"] == "unknown" and waiting["coverage"]["state"] == "held"
    assert waiting["intersection"] == "held"
    assert evaluate("missing entry", base._replace(entry=None))["coverage"]["state"] != "supported"
    adverse = base._replace(sale=None, risk=base.risk._replace(no_adverse=False))
    assert evaluate("adverse despite missing sale", adverse)["risk"]["state"] == "held"
    assert evaluate("prior cancellation", adverse._replace(
        baseline=base.baseline._replace(approved=False)))["baseline"] == "held"
    for shift in (-1, 1):
        wrong = base.entry.minimum_raw + shift
        for changes in (dict(request_raw=wrong), dict(input_raw=wrong),
                        dict(request_raw=wrong, input_raw=wrong)):
            result = evaluate("reverse unit", base._replace(sale=base.sale._replace(**changes)))
            assert result["unwind"]["state"] != "supported"

    for field in ("position", "slot", "coin", "pool", "amount", "bps"):
        altered = base.scope._replace(**{field: getattr(base.scope, field) + 1})
        result = evaluate(field, base._replace(sale=base.sale._replace(scope=altered)))
        assert result["unwind"]["state"] != "supported"
    for field, rate, nominal in (("entry", 73, 999899), ("sale", 73, 614486), ("sale", 0, 610000)):
        leg = getattr(base, field)._replace(reported_bps=rate, nominal_raw=nominal)
        assert abs(leg.minimum_raw * 10000 - nominal * (10000 - rate)) < 10000
        result = evaluate("reported rate", base._replace(**{field: leg}))
        assert result["coverage" if field == "entry" else "unwind"]["state"] == "held"
    for axis in range(2):
        evaluate("stale publication", base._replace(
            published=_shift(base.published, axis, 61_000_000_000)))
        evaluate("future receipt", base._replace(
            sale=base.sale._replace(done=_shift(base.published, axis, 1))))
    evaluate("missing publication", base._replace(published=None))
    for fees in (None, (20001, 20000), (20000, 20001), (100000, 100000)):
        result = evaluate("fees", base._replace(fees_micro=fees))
        assert result["unwind"]["state"] != "supported"
    for rate in ("0.999999", "1.000001"):
        result = evaluate("nonpar", base._replace(rate=rate))
        assert result["unwind"]["state"] == "held"
    assert repr(base) == original
    return dict(synthetic_snapshots=dict(records), synthetic_count=sum(records.values()))


def check(api, fixture):
    return _bound() | _all_states(api["intersect"]) | _probes(api, fixture)
