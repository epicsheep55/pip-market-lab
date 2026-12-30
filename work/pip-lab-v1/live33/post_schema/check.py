"""Memory-only privacy and reconciliation examples for completed, selected slots."""
from copy import deepcopy
from hashlib import sha256
import json


def canonical(value):
    return json.dumps(value, sort_keys=True, allow_nan=False, separators=(",", ":"))


def digest(value):
    return sha256(canonical(value).encode()).hexdigest()


def summary(n, batches):
    assert len(batches) == 12
    out = dict(cycles=0, empty=0, reviews=0, requested=0, skipped=0, failed=0, complete=0)
    for slot, (monitor, scans, records) in enumerate(batches, start=n+1):
        assert type(monitor["cycle"]) is int and monitor["cycle"] == slot
        assert 0 <= len(scans) == len(records) <= 6
        skipped = complete = until = 0
        seen = set()
        for row, decision in zip(scans, records, strict=True):
            assert decision["mode"] == "live" and decision["event"] in ("skip", "approval")
            assert row["source"] == "live" and type(row["cycle"]) is int and row["cycle"] == slot
            assert 0 < row["at"] <= monitor["at"] < 253402300800
            key = row["evidence_hash"]
            assert key == digest(decision["evidence"]) and key not in seen
            seen.add(key)
            for field in ("source", "cycle", "at", "evidence_hash", "amount", "approved", "yes", "quote_coverage"):
                assert canonical(row[field]) == canonical(decision[field])
            assert type(row["quote_coverage"]) is bool
            label = row["quote_status"]
            assert type(label) is str and label
            assert label == decision["quote_status"] or (
                label == "Quote skipped · public reader unavailable"
                and decision["quote_status"] == "Missing full entry and exit quotes"
                and row.get("quote_check") == "not checked" and not row["quote_coverage"])
            first, last = row.get("quote_at"), row.get("exit_quote_at")
            if row["quote_coverage"]:
                assert type(first) in (int, float) and type(last) in (int, float)
                assert label == "Two-way quote checked" and 0 < first <= last <= row["at"] <= first + 60
                assert last - first <= 12
                assert (first, last) == (decision["evidence"]["quote_at"], decision["evidence"]["exit_quote_at"])
                complete += 1
                until = max(until, first + 60)
            else:
                assert first is None and last is None and label != "Two-way quote checked"
                skipped += int(label.startswith(("Quote skipped ", "Quote deferred ")))
        requested = len(scans) - skipped
        counts = dict(skipped=skipped, requested=requested, complete=complete, failed=requested-complete)
        expected = dict(cycle=slot, at=monitor["at"], fresh_until=until, **counts)
        assert canonical(monitor) == canonical(expected)
        out["cycles"] += 1
        out["empty"] += int(not scans)
        out["reviews"] += len(scans)
        for name, value in counts.items():
            out[name] += value
    return out


def fixtures():
    batch = []
    for cycle in range(41, 53):
        rows, journal = [], []
        start = cycle * 200
        for index, label in enumerate(("Two-way quote checked", "Quote deferred here", "Unavailable")[:cycle % 4]):
            mock = dict(sequence=cycle * 10 + index)
            if index == 0:
                mock.update(quote_at=start, exit_quote_at=start+12)
            row = dict(cycle=cycle, at=start+60, evidence_hash=digest(mock), source="live",
                       amount=0.42, approved=False, yes=0, quote_coverage=index == 0, quote_status=label)
            journal.append(dict(**row, mode="live", event="skip", evidence=mock, note="never-emit"))
            if index == 0:
                row.update(quote_at=start, exit_quote_at=start+12)
            rows.append(row)
        size = len(rows)
        # Publish after expiry. Freshness at review still counts, with no proof of freshness now.
        monitor = dict(cycle=cycle, at=start+90, skipped=int(size>=2), failed=int(size==3),
                       complete=int(size>=1), requested=size-int(size>=2), fresh_until=start+60 if size else 0)
        batch.append((monitor, rows, journal))
    return batch


def test():
    source = fixtures()
    out = summary(40, source)
    assert out == dict(cycles=12, empty=3, reviews=18, skipped=6, requested=12, complete=9, failed=3)
    assert all(type(value) is int for value in out.values()) and "never-emit" not in canonical(out)
    skipped = deepcopy(source)
    skipped[2][1][1].update(quote_check="not checked", quote_status="Quote skipped · public reader unavailable")
    skipped[2][2][1]["quote_status"] = "Missing full entry and exit quotes"
    assert summary(40, skipped) == out
    faults = ("gap", "late_pair", "stale", "bool", "payload", "swap", "extra", "missing",
              "monitor", "amount", "status_only_clock", "quote_relabel")
    for fault in faults:
        obs = deepcopy(source)
        monitor, rows, journal = obs[2]
        match fault:
            case "gap": obs[4] = obs[5]
            case "late_pair": rows[0]["exit_quote_at"] += 0.01
            case "stale":
                rows[0]["quote_at"] -= 0.01
                rows[0]["exit_quote_at"] -= 0.01
            case "status_only_clock": rows[0]["exit_quote_at"] -= 1
            case "quote_relabel": journal[1]["quote_status"] = "Unavailable"
            case "bool": monitor["complete"] = True
            case "payload": journal[0]["evidence"]["sequence"] += 1
            case "swap": journal.reverse()
            case "extra": journal.append(journal[-1])
            case "missing": journal.pop()
            case "monitor": monitor["failed"] = 0
            case "amount": journal[0]["amount"] += 0.000001
        try:
            summary(40, obs)
        except AssertionError:
            continue
        raise AssertionError(fault)
    print(canonical(dict(synthetic=out, adverse_cases_rejected=len(faults))))


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("assertions required")
    test()
