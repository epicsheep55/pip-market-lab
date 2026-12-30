"""Join the checked nomination lists. Read no prices, fills or account files."""
from collections import Counter
import csv
from datetime import datetime, timedelta, UTC
from hashlib import sha256
from io import StringIO
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
PIN = "ce97131c58ebc7d38140ebe2793599f4d84fd0c97b925e1ded0e4f76274d413c"
WEEK = "robustness/omit_jump"
SYMS = ("BNB", "BTC", "ETH", "SOL", "TAO", "XRP", "ZEC")
START = datetime(2025, 8, 1, tzinfo=UTC)
END = datetime(2026, 12, 1, tzinfo=UTC)
STEP = timedelta(hours=6)
TIMES = [(START + i * STEP).strftime("%Y-%m-%dT%H:%MZ") for i in range((END - START) // STEP)]


def checked(name, pin, manifest):
    content = (ROOT / name).read_bytes()
    assert sha256(content).hexdigest() == pin, name
    manifest[name] = pin
    return content.decode("utf-8")


def verified_json(name, pin, manifest):
    return json.loads(checked(name, pin, manifest))


def records(name, pin, manifest, columns):
    source = csv.reader(StringIO(checked(name, pin, manifest)), strict=True)
    assert next(source) == list(columns)
    for row in source:
        assert len(row) == len(columns)
        yield row


def plurality(votes):
    assert len(votes) == 9 and all(x in ("", *SYMS) for x in votes)
    ranking = sorted((votes.count(sym), sym) for sym in SYMS)
    first, second = ranking[-1], ranking[-2]
    return first[1] if first[0] >= 2 and first[0] > second[0] else ""


def classify(k, b):
    if not k and not b:
        return "", "both_blank"
    if not k:
        return "", "only_binance"
    if not b:
        return "", "only_kucoin"
    if k != b:
        return "", "conflict"
    return k, "agree"


def build():
    assert len(TIMES) == 1948 and TIMES[-488] == "2026-08-01T00:00Z"
    assert plurality([""] * 9) == plurality(["BTC"] + [""] * 8) == ""
    assert plurality(["BTC", "BTC", "ETH", "ETH"] + [""] * 5) == ""
    assert plurality(["BTC", "BTC", "ETH"] + [""] * 6) == "BTC"
    pins = {}
    source = verified_json("source/Choices.json", PIN, pins)
    inputs = verified_json("source/Inputs.json", source["inputs"], pins)
    support = verified_json("support/Choices.json", inputs["choices"], pins)
    method = verified_json("support/Choice-method.json", support["method"], pins)
    setup = verified_json("support/Setup-v2.json", method["Setup-v2.json"], pins)
    old = verified_json("Nominated.json", setup["Nominated.json"], pins)
    ideas = sorted(inputs["rules"])
    assert len(ideas) == 8 and all(name.startswith("ideas/") for name in ideas)
    method_names = [WEEK, *ideas]
    votes = {stamp: {} for stamp in TIMES}
    for rule, stamp, sym in records("Nominations.csv", old["source"], pins, ("rule", "decision_utc", "symbol")):
        if rule in method_names and stamp in votes:
            assert rule not in votes[stamp]
            votes[stamp][rule] = sym
    previous = {}
    for period, stamp, weekly, _, pick in records("support/Choices.csv", support["lists"], pins,
                                                 ("period", "decision_utc", "weekly", "confirmed", "plurality")):
        if period == "later" and stamp in votes:
            assert stamp not in previous
            previous[stamp] = (weekly, pick)
    assert list(previous) == TIMES
    options = records("source/Options.csv", source["files"]["Options.csv"], pins, ("decision", "weekly", *ideas))
    picks = records("source/Picks.csv", source["files"]["Picks.csv"], pins, ("decision", "kucoin", "binance"))
    rows = []
    for stamp, (at, *b_votes), (t, k, b) in zip(TIMES, options, picks, strict=True):
        assert stamp == at == t
        k_votes = [votes[stamp][name] for name in method_names]
        assert (k_votes[0], plurality(k_votes)) == previous[stamp] == (k_votes[0], k)
        assert plurality(b_votes) == b
        consensus, reason = classify(k, b)
        rows.append([stamp, k, b, consensus, reason])
    checks = {}
    for label, part in (("full", rows), ("restart", rows[-488:])):
        counts = Counter(r[4] for r in part)
        ref = source["overlap"][label]
        expected = dict(ref["events"])
        expected["agree"] = expected.pop("same")
        assert counts == expected
        k = {(t, v) for t, v, *_ in part if v}
        b = {(t, v) for t, _, v, *_ in part if v}
        assert k & b == {(t, v) for t, _, _, v, _ in part if v}
        assert (len(part), len(k), len(b), len(k & b), len(k | b)) == tuple(
            ref[key] for key in ("dates", "kucoin", "binance", "shared", "union"))
        checks[label] = dict(times=len(part), counts=counts, first=part[0][0], last=part[-1][0])
    body = StringIO()
    writer = csv.writer(body, lineterminator="\n")
    writer.writerow(("decision", "kucoin", "binance", "consensus", "reason"))
    writer.writerows(rows)
    schedule = body.getvalue().encode("utf-8")
    report = dict(inputs=pins, checks=checks, calendar_sha256=sha256(schedule).hexdigest(),
                  script_sha256=sha256(Path(__file__).read_bytes()).hexdigest(),
                  reconstructed_picks=2 * len(rows), vote_slots=18 * len(rows))
    return schedule, (json.dumps(report, indent=2, sort_keys=True) + "\n").encode("utf-8")


if __name__ == "__main__":
    if not __debug__ or sys.argv[1:] not in (["--save"], ["--verify"]):
        raise SystemExit("Use --save once, then --verify with assertions enabled.")
    calendar, receipt = build()
    for path, content in ((HERE / "Choices.csv", calendar), (HERE / "Receipt.json", receipt)):
        if sys.argv[1] == "--save":
            with path.open("xb") as dest:
                dest.write(content)
        assert path.read_bytes() == content
        print(path.name, sha256(content).hexdigest())
    print(json.loads(receipt)["checks"])
