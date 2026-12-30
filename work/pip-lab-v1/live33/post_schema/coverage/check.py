"""Offline model of a fixed twelve-cycle read. All inputs are synthetic projections."""

import hashlib
import json
from pathlib import Path

SOURCE = Path(__file__).resolve().parents[2] / "operator/trial02/core"
N = 40  # synthetic completed baseline
TARGET = set(range(N + 1, N + 13))


def require(condition, why):
    if not condition:
        raise ValueError(why)


def source_checks():
    for name, pin in {
        "pipeline.py": "bdf598b311fb890a9286806c7ff1e0c8b6c8b68cf95a4e6c2e81a6e9041870f1",
        "storage.py": "05aa5782f3628dc4530c3799d7a5dad59d0d677362c491d23f39671079b49948",
    }.items():
        data = (SOURCE / name).read_bytes()
        require(hashlib.sha256(data).hexdigest() == pin, "publication source drift")
        text = data.decode()
        if name == "storage.py":
            require(text.index("for i in (3, 2, 1)") < text.index("f.write(line)")
                    and 'path.stat().st_size + len(line) > 8 * 1024 * 1024' in text, "rotation")
        else:
            require(text.index("append(self.log, record)") < text.index('self.status.pop("reserved_cycle"')
                    < text.index('self.publish("watching")'), "publication order")
            require('self.status["reserved_cycle"] = self.cycle + 1' in text
                    and "reserved == finished + 1" in text, "reservation semantics")


def line(c, tag=1, outcome=True):
    # Synthetic slot tag represents a stable candidate match within this cycle.
    return (json.dumps({"cycle": c, "slot": tag, "ok": outcome}) + "\r\n").encode()


def status(c, slots=(1,), phase="watching", run=1):
    return {"cycle": c, "projection": tuple((s, True) for s in slots),
            "phase": phase, "run_id": run, "reserved_cycle": c + 1 if phase == "scanning" else None}


def inspect(cut, snapshots, journal_views, checkpoints=None):
    """Use an observed run and retained byte cut. Never infer a missing publication.

    Views are complete synthetic four-segment snapshots indexed by suffix.
    Re-observing a snapshot is harmless. A second physical row for the same
    candidate is ambiguous even when its contents happen to agree. A checkpoint
    records which publications were already observed at a particular view.
    """
    if not cut or not cut.endswith(b"\n"):
        return "missing_cut"
    published = {}
    for row in snapshots:
        if row["run_id"] != 1:
            return "run_changed"
        c = row["cycle"]
        if row["phase"] != "watching" or c not in TARGET:
            continue
        if c not in published and c < max(published, default=N):
            return "publication_reversal"
        projection = row["projection"]
        if published.setdefault(c, projection) != projection:
            return "conflicting_publication"
    committed = b""
    partial = b""
    retained = b""
    for i_view, segments in enumerate(journal_views):
        if not segments or set(segments) != set(range(max(segments) + 1)) or max(segments) > 3:
            return "missing_segment"
        if any(i and not body.endswith(b"\n") for i, body in segments.items()):
            return "truncated_archive"
        stream = b"".join(segments[i] for i in sorted(segments, reverse=True))
        if stream.count(cut) != 1:
            return "cut_lost_or_ambiguous"
        suffix = retained + stream.split(cut, 1)[1]
        if not suffix.startswith(committed + partial):
            return "history_changed"
        end = suffix.rfind(b"\n") + 1
        committed, partial = suffix[:end], suffix[end:]
        if checkpoints and i_view in checkpoints:
            # Advance only over a previously witnessed, contiguous prefix whose
            # ordered decisions all match the completed publications in hand.
            witnessed = checkpoints[i_view]
            ids = [s["cycle"] for s in witnessed]
            if (not ids or ids != list(range(N + 1, N + 1 + len(ids)))
                    or any(s["run_id"] != 1 or s["phase"] != "watching"
                           or published.get(s["cycle"]) != s["projection"] for s in witnessed)):
                return "invalid_checkpoint"
            prefix = b"".join(line(s["cycle"], tag, result) for s in witnessed
                              for tag, result in s["projection"])
            if len(prefix) <= len(retained) or not committed.startswith(prefix):
                return "invalid_checkpoint"
            next_cut = prefix.splitlines(keepends=True)[-1]
            if stream.count(next_cut) != 1:
                return "invalid_checkpoint"
            retained, cut = prefix, next_cut
    rows = {}
    last = N
    for raw in committed.splitlines():
        try:
            row = json.loads(raw)
        except (UnicodeError, ValueError):
            return "malformed_line"
        c, tag = row["cycle"], row["slot"]
        if c < last:
            return "cycle_reversal"
        last = c
        if c not in TARGET:
            continue
        group = rows.setdefault(c, {})
        if tag in group:
            return "duplicate_row" if group[tag] == row["ok"] else "conflicting_row"
        group[tag] = row["ok"]
    if partial:
        return "pending_tail"
    if set(published) != TARGET:
        return "incomplete_publications"
    for c in TARGET:
        actual = tuple(rows.get(c, {}).items())
        if actual != published[c] and sorted(actual) == sorted(published[c]):
            return "within_cycle_reversal"
        if actual != published[c]:
            return "incomplete_or_mismatched_rows"
    return "complete"


def check():
    source_checks()
    cut = line(N)
    completed = [status(c) for c in sorted(TARGET)]
    journal = [line(c) for c in sorted(TARGET)]
    whole = cut + b"".join(journal)
    early = whole[:-len(journal[-1])]
    rotated = {3: cut + b"".join(journal[:3]), 2: b"".join(journal[3:6]),
               1: b"".join(journal[6:9]), 0: b"".join(journal[9:])}
    observations = {}

    def probe(name, expected, snapshots=completed, views=None, baseline=cut, checkpoints=None):
        result = inspect(baseline, snapshots, [{0: whole}] if views is None else views, checkpoints)
        require(result == expected, name + " returned " + result)
        observations[name] = result

    probe("target_only", "complete")
    probe("before_and_after_excluded", "complete", [status(N), *completed, status(N + 13)],
          [{0: line(N - 1) + whole + line(N + 13)}])
    probe("reopen_rotated_views", "complete", views=[{0: early}, rotated, rotated])
    probe("missing_cut", "missing_cut", baseline=None)
    probe("cut_rotated_out", "cut_lost_or_ambiguous", views=[{0: whole[len(cut):]}])
    probe("rotation_gap", "missing_segment", views=[{i: b for i, b in rotated.items() if i != 2}])
    probe("repeated_publication", "complete", completed * 2)
    probe("conflicting_publication", "conflicting_publication", [*completed, status(N + 4, ())])
    probe("duplicate_decision", "duplicate_row", views=[{0: whole + journal[-1]}])
    probe("changed_decision", "conflicting_row", views=[{0: whole + line(N + 12, outcome=False)}])
    probe("journal_first", "incomplete_publications", completed[:-1])
    probe("publication_first", "incomplete_or_mismatched_rows", views=[{0: early}])
    probe("both_arrive", "complete", views=[{0: early}, {0: whole}])
    probe("reservation_is_not_completion", "incomplete_publications",
          completed[:-1] + [status(N + 11, phase="scanning")])
    probe("crash_skips_cycle", "incomplete_publications", completed[:-1] + [status(N + 13)])
    probe("different_run", "run_changed", completed[:-1] + [status(N + 12, run=2)])
    probe("partial_current", "pending_tail", views=[{0: whole[:-4]}])
    probe("valid_json_missing_newline", "pending_tail", views=[{0: whole[:-2]}])
    probe("completed_partial", "complete", views=[{0: whole[:-4]}, {0: whole}])
    probe("partial_rotated", "truncated_archive", views=[{1: early[:-1], 0: journal[-1]}])
    probe("rewrite_before_cursor", "history_changed", views=[{0: whole}, {0: early}])
    probe("corrupt_complete_line", "malformed_line", views=[{0: early + b"{\n"}])
    probe("explicit_empty_cycle", "complete", completed[:-1] + [status(N + 12, ())], [{0: early}])
    probe("multiple_candidates", "complete", completed[:-1] + [status(N + 12, (1, 2))],
          [{0: whole + line(N + 12, 2)}])
    probe("reversed_candidates", "within_cycle_reversal", completed[:-1] + [status(N + 12, (1, 2))],
          [{0: early + line(N + 12, 2) + journal[-1]}])
    probe("cycle_reversal_across_segments", "cycle_reversal",
          views=[{1: cut + journal[1], 0: journal[0] + b"".join(journal[2:])}])
    probe("publication_reversal", "publication_reversal", [completed[1], completed[0], *completed[2:]])
    before = {3: cut + b"".join(journal[:2]), 2: b"".join(journal[2:4]),
              1: b"".join(journal[4:6]), 0: b"".join(journal[6:8])}
    aged = {3: before[2], 2: before[1], 1: before[0], 0: b"".join(journal[8:])}
    probe("oldest_lost_after_proof", "complete", views=[before, aged], checkpoints={0: completed[:8]})
    probe("oldest_lost_before_proof", "cut_lost_or_ambiguous", views=[before, aged])
    probe("lost_incremental_cut", "cut_lost_or_ambiguous",
          views=[before, aged], checkpoints={0: completed[:2]})
    probe("checkpoint_with_gap", "invalid_checkpoint", views=[before, aged],
          checkpoints={0: completed[1:8]})
    probe("checkpoint_too_early", "invalid_checkpoint", views=[before, aged],
          checkpoints={0: completed[:9]})
    return {"fixed_cycles": len(TARGET), "fixtures": len(observations),
            "complete": list(observations.values()).count("complete"), "outcomes": observations}


if __name__ == "__main__":
    print(json.dumps(check(), sort_keys=True))
