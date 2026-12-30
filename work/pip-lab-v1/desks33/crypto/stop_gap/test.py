"""Independent aggregate checks on original sealed receipts, without invented rows."""
from collections import Counter
import json
from pathlib import Path
import runpy
from unittest.mock import patch


def test():
    module = runpy.run_path(str(Path(__file__).with_name("history.py")))
    reads = Counter()
    original = Path.read_bytes

    def record(path):
        reads[path.name] += 1
        return original(path)

    with patch.object(Path, "read_bytes", record):
        actual, (r, d, o, cuts) = module["checked"]()
    assert reads["ObservedHashes.json"] == 1 and len(reads) == 21 and max(reads.values()) == 1
    assert r["start_us"] == o["start_us"] and len(d["cuts"]) == len(cuts) == actual["cycles"]
    assert actual == module["check"]()
    assert json.loads(json.dumps(actual, allow_nan=False)) == actual
    base = module["ROOT"] / "one"
    rounds = [json.loads((base / f"Round{i}.json").read_bytes()) for i in (1, 2, 3)]
    rows = [r for batch in rounds for c in batch["cycles"] for r in c["rows"]]
    assert len(rows) == actual["selected"] == 36
    assert len({r["coin"] for r in rows}) == actual["unique"] == 11
    assert sum(r["preflight"] is None for r in rows) == actual["preconditions"]["repeat"] == 25
    assert sum(r["preflight"] is False for r in rows) == 8
    assert [sum(q["kind"] == "entry" for q in batch["requests"])
            for batch in rounds] == actual["assignments_by_round"] == [2, 1, 0]
    assert Counter(r["attempt"]["reason"] for r in rows if r["attempt"]) == actual["stops"]
    assert actual["stops"] == dict(exit_response=1, entry_impact=1, entry_wrong_pool=1)
    assert actual["preconditions"] == dict(repeat=25, issuer_alias_unresolved=3, assigned=3,
                                          safety_refused=2, issuer_scope_unknown=2, unsupported_amount=1)
    assert actual["requests"] == dict(price=3, entry=3, sale=1)
    assert actual["entry_validated"] == 1 and actual["assigned_no_reverse"] == 2
    assert actual["assigned_missing_pair"] == 3 and actual["rate_recipients"] == 4
    assert actual["vote_totals"] == {"0": 32, "2": 4}
    assert actual["discovery_priced"] == 715 and actual["realized_proceeds"] is None
    assert not any(actual[k] for k in ("paired", "approved", "realized_exits", "expired_attempts"))
    assert actual["chronology"] == dict(start_utc="2026-12-30T15:28:22.622442+00:00",
        elapsed_ns=330638392000, min_send_gap_ns=2153126100, max_cycle_to_publish_ns=5658217900,
        max_stage_to_publish_ns=3392060900, max_entry_send_to_publish_ns=2297000000, discovery_expired=0)
    return True


if __name__ == "__main__":
    assert test()
    print("PASS frozen history")
