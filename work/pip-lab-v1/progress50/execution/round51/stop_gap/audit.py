"""PIP-402. Historical decision time and synthetic evidence time remain separate."""
from datetime import datetime, timezone
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path

LAB = Path(__file__).resolve().parents[3]
PINS = {
    "ideas/round47/Plan.md": "96b04c5aa701d49e2534c591100390782e3db430aee382ff8420d8225d362f32",
    "evidence/round47/months/audit.py": "9ca3845a969f1ae9aa65c94e3d2d3ba587c2401b3ec5a38bacddbcf9f15b2748",
    "evidence/round47/witness.py": "ed04e061167ccdd1441812f94a560741c87a9161e0e3d4c80489214da47d6b12",
    "evidence/round47/Template.json": "f918d1174d17e9b196ae9fc66814538fc86e81283091c9e84c8204a25c2561bc",
}


def _read(name):
    path = LAB / name
    assert path.resolve() == path
    raw = path.read_bytes()
    assert sha256(raw).hexdigest() == PINS[name]
    return raw.decode("utf-8")


def basis():
    plan = _read("ideas/round47/Plan.md")
    assert all(k in plan for k in ("six-hour UTC review", "D−168 through D−1", "D+1h", "D+25h"))
    clocks = _read("evidence/round47/months/audit.py")
    for test in ("0 <= review - source <= 90", "0 <= scan - source <= 90",
                 "0 <= review - asked <= 60", "sale - buy > 12", "_seconds(expiry) <= review",
                 "buy <= buy_received <= sale <= sale_received <= scan"):
        assert test in clocks
    assert 'MODE = "synthetic-only"' in _read("evidence/round47/witness.py")
    example = json.loads(_read("evidence/round47/Template.json"))
    assert example["mode"] == "synthetic-only"
    body = example["body"]
    selected = body["rows"][body["selected"]]
    handoff = body["handoff"]
    review_ms = body["review_at"] * 1000
    assert selected["at_ms"] == review_ms == handoff["screen"]["at"] * 1000
    assert selected["market_ms"] == selected["migration_ms"] == review_ms - 90000
    b, s = [handoff["receipts"][k] for k in ("buy", "sale")]
    assert b["requested_at"] <= b["received_at"] <= s["requested_at"] <= s["received_at"] <= body["review_at"]
    assert review_ms - b["requested_at"] * 1000 == 60000
    assert (s["requested_at"] - b["requested_at"]) * 1000 == 12000
    assert review_ms < int(datetime(2025, 8, 1, tzinfo=timezone.utc).timestamp()) * 1000
    return dict(source_pins=len(PINS), example_market_age_ms=90000, example_buy_age_ms=60000,
                example_leg_gap_ms=12000, example_historical_overlap=False)


def check(fixture, compare):
    facts = basis()
    control = fixture()
    clocks = {
        "signal": {"decision_ms": 940000, "known_ms": 940000},
        "market": {"captured_ms": 910000, "migration_ms": 910000},
        "risk": {"scan_ms": 1000000, "recorded_ms": 1000000, "review_ms": 1000000},
    }
    for group, items in clocks.items():
        for key, value in items.items():
            assert type(control[group][key]) is int and control[group][key] == value
    counts = {}

    def verify(p, kind, expected=False):
        unchanged = deepcopy(p)
        result = compare(p)
        assert p == unchanged
        assert result["fictional_match"] is expected, kind
        assert type(result["reasons"]) is list and bool(result["reasons"]) is not expected, kind
        assert result["trusted"] is result["live_authority"] is False
        assert result["verified_trades"] == result["official_credit"] == 0
        counts[kind] = counts.get(kind, 0) + 1

    verify(deepcopy(control), "controls", True)
    cosmetic = deepcopy(control)
    cosmetic["signal"]["ticker"] = "ALIAS"
    verify(cosmetic, "controls", True)
    for group, items in clocks.items():
        for key, value in items.items():
            p = deepcopy(control)
            del p[group][key]
            verify(p, "missing")
            for bad in (None, True, str(value), float(value), -1):
                p = deepcopy(control)
                p[group][key] = bad
                verify(p, "invalid_clock")
            for delta in (-1, 1):
                p = deepcopy(control)
                p[group][key] += delta
                verify(p, "one_ms_change")

    # Coherent alternative times still lack the exact pinned example's provenance.
    for groups, delta in ((("signal",), -1), (("risk",), -1), (("risk",), 1),
                          (("market",), 1), (("signal", "market", "risk", "buy", "sale"), 1)):
        p = deepcopy(control)
        for group in groups:
            for key, value in p[group].items():
                if key.endswith("_ms") and value is not None:
                    p[group][key] += delta
        verify(p, "coordinated_changes")

    # Apparent historical ticker agreement cannot move late knowledge before decision D.
    decision = int(datetime(2025, 8, 1, tzinfo=timezone.utc).timestamp()) * 1000
    for delay in (0, 1, 3600000):
        p = deepcopy(control)
        shift = decision - p["signal"]["decision_ms"]
        for group in ("signal", "market", "risk", "buy", "sale"):
            for key, value in p[group].items():
                if key.endswith("_ms") and value is not None:
                    p[group][key] += shift
        p["signal"]["known_ms"] += delay
        assert p["signal"]["ticker"] == p["market"]["ticker"]
        verify(p, "archived_clock_rewrites")
    # A report received after review is not evidence at review, even with an earlier scan label.
    late = deepcopy(control)
    late["risk"].update(scan_ms=999999, recorded_ms=1000001)
    verify(late, "late_risk_record")
    assert sum(counts.values()) == 67
    return dict(**facts, checks=sum(counts.values()), accepted_controls=counts["controls"],
                expected_holds=sum(counts.values()) - counts["controls"], groups=counts)
