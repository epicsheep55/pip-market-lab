"""PIP-232 synthetic scanner safety counterexamples. No data access outside this folder."""
from __future__ import annotations

import csv
from dataclasses import dataclass
import datetime as dt
from fractions import Fraction
import hashlib
import io
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent
START = int(dt.datetime(2000, 1, 1, tzinfo=dt.timezone.utc).timestamp())
SEED, N, CHARGES = 232, 120, (40, 100)
IDs = tuple(g + str(j) for g in "AB" for j in range(10))
FILES = ("Plan.md", "challenge.py", "checks.py")


def need(flag, reason="invalid case"):
    if not flag:
        raise ValueError(reason)


def blob(obj):
    return (json.dumps(obj, ensure_ascii=True, sort_keys=True, indent=2, allow_nan=False) + "\n").encode()


def digest(b):
    return hashlib.sha256(b).hexdigest()


def write_once(path, payload):
    need(path.parent == ROOT and path.resolve() == path, "path")
    with path.open("xb") as stream:
        stream.write(payload)
    need(path.read_bytes() == payload, "changed file")


def lock():
    return {f: digest((ROOT / f).read_bytes()) for f in FILES}


def utc():
    return dt.datetime.now(dt.timezone.utc).isoformat()


@dataclass(frozen=True, slots=True)
class Message:
    parent: str
    source: str
    event: int
    seen: int
    score: int


@dataclass(frozen=True, slots=True)
class ToySale:
    entry: int
    exit: int
    receipt: int
    outcome: int
    hidden: bool


def make(i):
    need(type(i) is int and 0 <= i < N, "minute")
    t = START + i * 60 + 10
    truth, clean, dirty = {}, [], []
    for uid in IDs:
        group, j = uid
        r = (i + int(j) + SEED) % 10
        win = r < (8 if group == "A" else 2)
        missing = r == 9 if group == "A" else r >= 6
        truth[uid] = ToySale(t + 1, t + 31, t + 32, 200 if win else -200, missing)
        clean.append(Message(uid, "base", t - 3, t - 2, 1))
        dirty.append(clean[-1])
        if group == "A":
            for q in range(1, 10):
                lag = 3 if q <= 4 else 80
                dirty.append(Message(uid, f"copy{q}", t - lag, t - lag + 1, 1))
        dirty.append(Message(uid, "revision", t, t + 32, int(win)))
    return t, clean, dirty, truth


def select(items, t, *, aliases="clean", inclusive=False, use_receipt=True, group=None):
    """Decision data only. Counterexample switches are used separately from the sound filter."""
    need(aliases in ("clean", "current", "all") and group in (None, "A"))
    parents = {}
    for q in items:
        need(type(q.event) is int and type(q.seen) is int and q.event <= q.seen, "bad time")
        need(q.parent in IDs and type(q.score) is int and q.score in (0, 1), "invalid message")
        if q.event > t or (q.event == t and not inclusive):
            continue
        if use_receipt and q.seen >= t:
            continue
        if aliases != "all" and q.event < t - 15:
            continue
        if group is not None and q.parent[0] != group:
            continue
        parents.setdefault(q.parent, []).append(q)
    result = []
    for uid, rows in sorted(parents.items()):
        base_rows = [q for q in rows if q.source != "revision"]
        if not base_rows:
            continue
        need(len({q.score for q in base_rows}) == 1, "conflicting current reports")
        # The deliberate leak propagates the last score across earlier aliases.
        stamp = max(q.event for q in rows)
        scores = {q.score for q in rows if q.event == stamp}
        need(len(scores) == 1, "time tie")
        if scores == {1}:
            result += [uid] * (1 if aliases == "clean" else len(base_rows))
    return result


def summary(ids, truth, hide, t):
    known, truth_sum = [], 0
    for uid in ids:
        label = truth[uid]
        need(t < label.entry < label.exit < label.receipt < t + 60, "sale chronology")
        need(label.outcome in (-200, 200), "outcome")
        truth_sum += label.outcome
        if not hide or not label.hidden:
            known.append(label.outcome)
    a, z = len(ids), len(known)
    return {"attempts": a, "parent_minutes": len(set(ids)), "priced": z, "missing": a - z,
            "wins": known.count(200), "losses": known.count(-200),
            "visible_bp_sum": sum(known), "truth_bp_sum": truth_sum}


def group_rows(t, clean, dirty, truth, omit=None):
    pristine = select(clean, t)
    verified = select(dirty, t)
    planted = select(dirty, t, group="A")
    need(pristine == verified == select(reversed(dirty), t) == list(IDs), "clean identity")
    need(pristine == select(dirty, t, use_receipt=False) == select(dirty, t, inclusive=True), "clock identity")
    late = select(dirty, t, inclusive=True, use_receipt=False)
    copies = select(dirty, t, aliases="all")
    settings = [
        ("untouched", pristine, False),
        ("cleaned", verified, False),
        ("repeat_current", select(dirty, t, aliases="current"), False),
        ("repeat_stale", copies, False),
        ("strict_event_only", select(dirty, t, use_receipt=False), False),
        ("strict_receipt_inclusive_event", select(dirty, t, inclusive=True), False),
        ("leak", late, False),
        ("missing", verified, True),
        ("copies_missing", copies, True),
        ("copies_missing_leak", select(dirty, t, aliases="all", inclusive=True, use_receipt=False), True),
        ("planted", planted, False),
        ("planted_missing", planted, True),
    ]
    if omit:
        settings.append(("planted_omit", [q for q in planted if q != omit], False))
    rows = {}
    for case, ids, hide in settings:
        stats = summary(ids, truth, hide, t)
        rows[case] = dict(stats, ids_sha256=digest(blob(ids)))
    return rows


def ratio(value):
    return f"{value.numerator}/{value.denominator}"


def generic(total):
    need(total["attempts"] == total["priced"] + total["missing"])
    need(total["priced"] == total["wins"] + total["losses"])
    a, z, m = total["attempts"], total["priced"], total["missing"]
    need(a > 0 and 0 < total["parent_minutes"] <= a)
    obs, actual = total["visible_bp_sum"], total["truth_bp_sum"]
    result = dict(total, coverage=ratio(Fraction(z, a)), charges={})
    for charge in CHARGES:
        observed = Fraction(obs, z) - charge if z else None
        true = Fraction(actual, a) - charge
        low = Fraction(obs - 200 * m, a) - charge
        high = Fraction(obs + 200 * m, a) - charge
        need(low <= true <= high, "bounds")
        if m == 0:
            need(low == high == observed == true, "complete")
        result["charges"][str(charge)] = dict(
            visible=ratio(observed) if z else None,
            full_known_only=ratio(observed) if m == 0 else None,
            truth=ratio(true), lower=ratio(low), upper=ratio(high))
    return result


def verdict(rows):
    cases = rows["cases"]
    for alias in ("untouched", "strict_event_only", "strict_receipt_inclusive_event"):
        def observations(case):
            return {k:v for k,v in case.items() if k != "admissible_counterfactual"}
        need(observations(cases["cleaned"]) == observations(cases[alias]), "event check")
    for label in ("repeat_current", "leak", "missing"):
        need(Fraction(cases[label]["charges"]["40"]["visible"]) > 0, "false positive missing")
    for k, c in cases.items():
        ok = c["missing"] == 0 and k in ("cleaned", "untouched", "planted", "planted_omit")
        need(c["admissible_counterfactual"] is ok, "admission")
        for fee in c["charges"].values():
            if c["missing"]:
                need(fee["full_known_only"] is None, "unknown promoted")
            if k == "cleaned":
                need(Fraction(fee["truth"]) <= 0, "clean control unexpectedly positive")
            if k in ("planted", "planted_omit"):
                need(Fraction(fee["truth"]) > 0, "planted control failed")
            need(Fraction(fee["lower"]) <= Fraction(fee["truth"]) <= Fraction(fee["upper"]))


def score():
    totals = {uid: 0 for uid in IDs if uid[0] == "A"}
    for i in range(N):
        t, clean, dirty, truth = make(i)
        for uid in select(dirty, t, group="A"):
            totals[uid] += truth[uid].outcome - CHARGES[0]
    omit = min(totals, key=lambda k: (-totals[k], k))
    groups, observations = {}, []
    for i in range(N):
        t, clean, dirty, truth = make(i)
        for case, stats in group_rows(t, clean, dirty, truth, omit).items():
            observations.append(dict(minute=i, second=t, case=case, **stats))
            base = groups.setdefault(case, {})
            for key, val in stats.items():
                if key != "ids_sha256":
                    base[key] = base.get(key, 0) + val
    stream = io.StringIO()
    writer = csv.DictWriter(stream, list(observations[0]), lineterminator="\n")
    writer.writeheader()
    writer.writerows(observations)
    per_minute = stream.getvalue().encode("ascii")
    scores = {"seed": SEED, "synthetic": True, "unit": "net basis points per equal selection",
              "distinct_rotations": 10, "cash_bp": 0, "minutes": N, "omitted_parent": omit,
              "net_by_planted_parent_bp_sum_at_40": totals, "minutes_csv_sha256": digest(per_minute),
              "cases": {}}
    for name, group in groups.items():
        s = generic(group)
        s["admissible_counterfactual"] = s["missing"] == 0 and name in {
            "untouched", "cleaned", "planted", "planted_omit"}
        scores["cases"][name] = s
    verdict(scores)
    return scores, per_minute


def main():
    need(sys.version_info[:2] == (3, 12) and sys.flags.isolated and sys.flags.no_site
         and sys.dont_write_bytecode and __debug__, "isolated Python 3.12")
    cmd, *more = sys.argv[1:]
    pinpath = ROOT / "Freeze.json"
    if cmd == "freeze" and not more:
        need(not any((ROOT / name).exists() for name in ("Minutes.csv", "Results.json", "Receipt.json")))
        pin = blob({"source": lock(), "when": utc()})
        write_once(pinpath, pin)
        print("frozen", digest(pin))
        return
    need(cmd in ("score", "check") and len(more) == 1, "explicit stage")
    seal = pinpath.read_bytes()
    need(more[0] == digest(seal) and json.loads(seal)["source"] == lock(), "seal")
    summary_doc, rows = score()
    output = {"Results.json": blob(summary_doc), "Minutes.csv": rows}
    manifest = {"seal": digest(seal), "outputs": {k: digest(v) for k, v in output.items()}}
    receipt = ROOT / "Receipt.json"
    if cmd == "score":
        need(not receipt.exists() and all(not (ROOT / key).exists() for key in output))
        for name, contents in output.items():
            write_once(ROOT / name, contents)
        write_once(receipt, blob(dict(manifest, when=utc())))
    saved = json.loads(receipt.read_bytes())
    need(saved.pop("when") > json.loads(seal)["when"] and saved == manifest)
    need(all((ROOT / name).read_bytes() == v for name, v in output.items()))
    print("checked", digest(receipt.read_bytes()), "cases", len(summary_doc["cases"]))


if __name__ == "__main__":
    main()
