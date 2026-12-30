"""PIP-381. Frozen synthetic time labels. Inspect only the staged source, never its runtime."""
import ast
from collections import Counter
from copy import deepcopy
from hashlib import sha256
from math import nextafter, inf
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3] / "steps/screen/strict"
PINS = {
    "core/pipeline.py": "0f7c8f9d2bf3f9bc37c0ba3f0b6a4f797208dbccdcf432e1a5aadf6086ec8687",
    "core/evidence_status.py": "db314b9686e4c05e6cbe414a47c8ba3bcc56d0919264c02697d531d071f77ad9",
    "agents/proof.py": "74afc5072b27fc5fb59e7aea0496df0a4a4b761b118e0614c2654a8bf25bf82b",
    "agents/common.py": "5c04527e02e06b2bd8e5db500ade250de33ab10a4bf2a0ffdc930987e81115e1",
    "data/entry_quotes.py": "b9b7930a2aa183ee7655d90adf9adc81f5956e943dd484919183fa188eeaf496",
}


def _source():
    files = {}
    for name, digest in PINS.items():
        path = ROOT / name
        assert path.resolve() == path
        data = path.read_bytes()
        assert sha256(data).hexdigest() == digest
        files[name] = ast.unparse(ast.parse(data))
    pipe = files["core/pipeline.py"]
    steps = ["self.engine.evaluate(token, book, clock(), **extra)",
             "self.engine.evaluate(token, current, clock(), **extra)",
             "at = clock()", "scan = {'at': at,", "**describe(token, plan, at)",
             "record = {**scan,"]
    offset = 0
    for step in steps:
        offset = pipe.index(step, offset) + len(step)
    assert "route = quote_problem(c, p, now)" in files["core/evidence_status.py"]
    proof = files["agents/proof.py"]
    assert "QUOTE_TTL = 60" in proof
    for stamp in ("quote_at", "exit_quote_at"):
        assert f"fresh(c.{stamp}, now, QUOTE_TTL)" in proof
    assert "0 <= c.exit_quote_at - c.quote_at <= 12" in proof
    assert "number(stamp) and 0 <= now - stamp <= limit" in files["agents/common.py"]
    assert "at <= back_at <= now <= at + 12" in files["data/entry_quotes.py"]


def _base():
    return dict(source="live", mode="live", event="skip", at=100, reference_only=True,
                approved=False, entered=False, amount=0.5, quote_coverage=True,
                quote_status="Two-way quote checked", vetoes=["MACRO_CHIEF"],
                votes=[dict(agent="MACRO_CHIEF", vote="NO", reason="Impact 1.01% exceeds the 1% cap")],
                evidence=dict(source="live", quote_status="verified", quote_full=True, quote_at=96,
                              exit_quote_at=98, entry_quote_raw=500000, tokens_quote_raw=170000,
                              return_quote_raw=512345, impact_pct=1.01, quote_usdc_price=None))


def fixtures():
    ok, bad, old, future, unknown = "within_60s", "bad_sequence", "stale", "future", "unknown"
    # Each tuple states the scan age separately from the later display age.
    data = (
        ("same_time", 100, 100, 100, ok, ok),
        ("usual", 96, 98, 100, ok, ok),
        ("fractional", 96.5, 98.5, 156.5, ok, ok),
        ("display_limit", 96, 98, 156, ok, ok),
        ("display_after_limit", 96, 98, nextafter(156, inf), ok, old),
        ("long_after", 96, 98, 1000, ok, old),
        ("review_limit", 40, 52, 100, ok, ok),
        ("review_after_limit", nextafter(40, -inf), 50, 100, old, old),
        ("both_stale", 30, 35, 120, old, old),
        ("only_entry_stale", 39, 50, 100, old, old),
        ("leg_limit", 88, 100, 105, ok, ok),
        ("leg_after_limit", 80, nextafter(92, inf), 100, bad, bad),
        ("reversed", 98, 96, 100, bad, bad),
        ("stale_reversed", 20, 19, 100, bad, bad),
        ("stale_wide", 20, 33, 100, bad, bad),
        ("sale_future", 96, 101, 100, future, future),
        ("both_future", 101, 102, 100, future, future),
        ("view_before_record", 96, 98, 99, ok, unknown),
        ("no_view", 96, 98, None, ok, unknown),
        ("view_bool", 96, 98, True, ok, unknown),
        ("view_text", 96, 98, "100", ok, unknown),
    )
    for name, entry, sale, viewed, review, display in data:
        row = _base()
        row["evidence"].update(quote_at=entry, exit_quote_at=sale)
        yield name, row, viewed, (review, display)
    for key in ("at", "quote_at", "exit_quote_at"):
        for label, value in (("missing", None), ("null", None), ("text", "98"), ("bool", True)):
            row = _base()
            target = row if key == "at" else row["evidence"]
            if label == "missing":
                del target[key]
            else:
                target[key] = value
            yield key + "_" + label, row, 100, (unknown, unknown)


def check(explain):
    _source()
    counts = Counter()
    for name, row, viewed, expected in fixtures():
        prior = deepcopy(row)
        result = explain(row, viewed_at=viewed)
        actual = result["review_age"], result["display_age"]
        assert actual == expected, (name, expected, actual)
        assert row == prior, name
        counts[" / ".join(expected)] += 1
    return dict(cases=counts.total(), pins=len(PINS), age_pairs=dict(sorted(counts.items())))


if __name__ == "__main__":
    import sys
    assert __debug__ and sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode
    assert sys.version_info[:2] == (3, 12)
    _source()
    rows = list(fixtures())
    assert len({name for name, *_ in rows}) == len(rows) == 33
    print(len(PINS), "pinned files,", len(rows), "synthetic clock fixtures, helper comparison separate")
