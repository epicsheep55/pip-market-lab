"""Read four sanitized PIP-355 artifacts only. No new price or fee calculation."""
from collections import Counter
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path


PINS = {
    "Plan.md": "e0cd485d42c75b655bf72c30e2006ebbd6f2eded549a37590df4d537a835cd76",
    "Attempt.json": "9609f6ae2fc2baf140bbdf1b68aa4f4c6846e11fadd9c4f67c075adb0ab5f155",
    "Rows.json": "81d49f7f978b99bd64f951aad278a314aad99205b63a84b20fdb329cc15f91e5",
    "Counts.json": "a833a6975fa16a3b81689a20b6ac76b010692feadf8865e2801ce1fe5a8de2f7",
}


def _require(valid, message):
    if not valid:
        raise ValueError(message)


def _read(steps):
    return {name: (steps / "window" / name).read_bytes() for name in PINS}


def _decode(files):
    for name, expected in PINS.items():
        _require(sha256(files[name]).hexdigest() == expected, "Changed " + name)
    return tuple(json.loads(files[name]) for name in ("Attempt.json", "Rows.json", "Counts.json"))


def _verified(r):
    return (all(r[k] is True for k in ("source", "dex", "confirmed", "covered", "same_mint",
                                      "same_pool"))
            and r["asset"] != r["pool"] and r["migration_at"] is not None
            and 0 <= r["at"] - r["migration_at"] <= 90)


def _check(attempt, rows, counts):
    _require(attempt["pins"][0] == PINS["Plan.md"] and counts["attempt"] == PINS["Attempt.json"]
             and counts["rows"] == PINS["Rows.json"], "Broken receipt chain")
    start, end = attempt["start"], attempt["end"]
    _require((start, end) == (1_798_586_580, 1_798_588_380)
             and end + 30 <= attempt["when"] < end + 600, "Window or read timing")
    study = counts["study"]
    _require(all(counts[k] is True for k in ("public_only", "disarmed_before", "disarmed_after"))
             and counts["automatic_credit"] is False and counts["first_age_on_read_seconds"] is None
             and study["verified_trades"] == 0 and study["live_authority"] is False
             and study["first"] is None and study["first_50"] is False
             and study["first_usable"] is False and study["qualified"] == [], "Unexpected authority")
    _require(len(rows) == 179 and all(r["i"] == i and start <= r["at"] < end
                                       for i, r in enumerate(rows)), "Row order or count")
    pairs = list(zip(rows, rows[1:]))
    _require(all(a["at"] <= b["at"] and a["cycle"] <= b["cycle"] for a, b in pairs),
             "Review chronology")
    left, right = rows[0]["at"] - start, end - rows[-1]["at"]
    gap = max(b["at"] - a["at"] for a, b in pairs)
    _require(max(left, right) <= 90 and gap <= 120 and study["coverage"] == dict(
        start_gap_s=left, end_gap_s=right, max_gap_s=gap, ok=True), "Coverage mismatch")
    _require(all(r["veto"] is True and r["macro"] is False for r in rows), "Lost veto")
    _require(all(r["quote"] is False and r["back"] is None and r["ceiling"] is None
                 for r in rows if r["i"] != 132), "Unpriced row changed")
    verified = [r for r in rows if _verified(r)]
    guard = [r for r in verified if r["migration"] is True and r["rug"] is True]
    half = [r for r in guard if r["principal"] == 500_000]
    for group, subset, expected, markets in (("all", rows, 179, 144), ("guard", guard, 37, 37),
                                             ("guard50", half, 18, 18)):
        saved = study[group]
        _require(len(subset) == expected == saved["rows"]
                 and sum(_verified(r) for r in subset) == markets == saved["markets_verified"]
                 and Counter(r["quote_reason"] for r in subset) == saved["reasons"]
                 and sum(r["quote"] is True for r in subset) == saved["usable"] == 1
                 and saved["approved"] == 0, "Quality counts for " + group)
    target = rows[132]
    _require(target in half and target["quote"] is True and target["quote_reason"] == "verified"
             and target["macro_reason"] == target["inferred"] == "cost"
             and target["impact_kind"] == "none" and target["side"] == target["band"] == "unknown"
             and target["exit_skipped"] is False and target["route_also"] is False
             and target["cycle"] == 17336 and target["at"] == 1798587910.2585723
             and target["migration_at"] == 1798587904.0 and target["base"] == "SOL"
             and (target["asset"], target["pool"]) == (51, 52), "Changed target evidence")
    _require(target["amount"] == target["principal"] == 500_000 and target["back"] == 482_295
             and target["fee"] == 30_000 and target["threshold"] == 535_000
             and target["ceiling"] == 3647, "Changed target amounts")
    # Compare recorded flags and values only. Never derive a new vote or price.
    _require(study["comparisons"] == [dict(i=132, principal=target["principal"],
             back=target["back"], fee=target["fee"], charged=target["threshold"],
             pass_charged=False, pass_zero=True, zero=475_000)], "Comparison mismatch")
    return dict(target)


def load(steps: Path) -> dict:
    return _check(*_decode(_read(steps)))


def tests():
    """Use only the sanitized packet. All changes exist in memory only."""
    files = _read(Path(__file__).resolve().parents[3] / "steps")
    packet = _decode(files)
    target = _check(*packet)
    assert target == packet[1][132] and target is not packet[1][132]
    count = 1
    for name in PINS:
        try:
            _decode({**files, name: files[name] + b" "})
        except ValueError:
            count += 1
        else:
            raise AssertionError("Changed bytes accepted")
    changes = (
        (0, ("when",), 1_798_588_389),
        (1, (132, "veto"), False),
        (1, (132, "macro"), True),
        (1, (132, "same_pool"), False),
        (1, (132, "migration_at"), 1_798_587_800),
        (1, (132, "back"), 482_294),
        (1, (132, "band"), "1to2"),
        (1, (132, "side"), "buy"),
        (1, (0, "back"), 0),
        (1, (132, "i"), 131),
        (2, ("study", "all", "rows"), 178),
        (2, ("study", "coverage", "ok"), False),
        (2, ("study", "comparisons", 0, "pass_charged"), True),
        (2, ("study", "verified_trades"), 1),
        (2, ("automatic_credit",), True),
    )
    for index, path, value in changes:
        changed = deepcopy(packet)
        item = changed[index]
        for key in path[:-1]:
            item = item[key]
        item[path[-1]] = value
        try:
            _check(*changed)
        except ValueError:
            count += 1
        else:
            raise AssertionError(path)
    return count
