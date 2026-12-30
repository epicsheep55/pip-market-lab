"""PIP-211. Verify pinned, sanitized visit receipts independently, entirely offline."""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
import re
import sys
import time

HERE = Path(__file__).resolve().parent
STUDY = HERE.parents[1] / "router_clock"
sys.path.insert(0, str(HERE))
from arithmetic import calculate

OPEN = int(datetime(2026, 12, 29, 0, 15, tzinfo=timezone.utc).timestamp() * 1000)
HOUR = 3_600_000
WINDOW = 240_000
NAMES = ("JUP", "RAY", "PYTH", "WSOL")
LOTS = ("minimum", "expected")
PIN = re.compile("[0-9a-f]{64}")
SOURCES = ("Plan.md", "Measures.md", "contract.py", "visit.py", "ledger.py", "test_contract.py")
INVENTORY = "4645a5fef55cf1b390c4f6b3ca3086a0546e040f6983146e4e405bd74a67e890"
ERRORS = frozenset("shape units asset terms quantity minimum impact other_path fee bad_pool "
                   "denied clock no_offer transport http timeout".split())


class Refused(ValueError):
    """Invalid or uncheckable evidence. Never silently discard it."""


def require(condition, explanation):
    if not condition:
        raise Refused(explanation)


def integer(x):
    return type(x) is int


def units(x):
    return integer(x) and 0 < x < 2**64


def fingerprint(s):
    return type(s) is str and PIN.fullmatch(s) is not None


def fields(obj, expected, where):
    require(type(obj) is dict and obj.keys() == set(expected.split()), f"{where} fields")


def encode(value):
    return (json.dumps(value, ensure_ascii=True, allow_nan=False, sort_keys=True,
                       separators=(",", ":")) + "\n").encode("ascii")


def sha(data):
    return sha256(data).hexdigest()


def checked_bytes(f, limit=1_000_000):
    require(f.resolve() == f and f.is_file() and f.stat().st_size <= limit, f"invalid file {f.name}")
    return f.read_bytes()


def public_record(f, pin):
    require(fingerprint(pin), "malformed pin")
    raw = checked_bytes(f, 128_000)
    require(pin == sha(raw), f"digest mismatch {f.name}")
    def no_fraction(value):
        raise Refused("non-integer JSON")
    try:
        obj = json.loads(raw.decode("ascii"), parse_float=no_fraction, parse_constant=no_fraction)
        # Equality also rejects duplicate JSON members, whitespace edits and alternate encodings.
        require(encode(obj) == raw and type(obj) is dict, f"noncanonical {f.name}")
    except (UnicodeError, ValueError, RecursionError) as exc:
        raise Refused(f"invalid record {f.name}") from exc
    return obj


def confirm_seal(folder, pin):
    seal = public_record(folder / "Seal.json", pin)
    fields(seal, "inputs time", "seal")
    require(integer(seal["time"]) and 0 < seal["time"] < OPEN, "late seal")
    frozen = {source: sha(checked_bytes(folder / source)) for source in SOURCES}
    frozen["prices.py"] = sha(checked_bytes(folder.parent / "direct_hour" / "prices.py"))
    frozen["identifiers"] = INVENTORY
    require(frozen == seal["inputs"], "source change")
    return seal["time"]


def agenda(i):
    """Named openings and sales. A new purchase follows the entire set of due resales."""
    order = [NAMES[(i + n) % 4] for n in range(4)]
    due = [h for h in (1, 3) if i >= h]
    if i == 21:
        due.append(20)
    work = [(ticker, h, branch) for ticker in order for h in due for branch in LOTS]
    if i < 21:
        work += [(ticker, 0, branch) for ticker in order for branch in ("buy", *LOTS)]
    return work


def price(entry, key):
    if entry is not None:
        q = entry["quotes"][key]
        if q["status"] == "ok":
            return q
    return None


def pick(entry):
    if entry is None or entry["index"] == 21:
        return None
    table = {}
    for ticker in NAMES[:-1]:
        q = price(entry, ticker + ".0.minimum")
        if q is None:
            return None
        table[ticker] = q["minimum"]
    return sorted(k for k in table if table[k] == max(table.values()))[0]


def timely(source, delay, sent):
    if source is None:
        return True
    lag = sent - source["got"]
    if not delay:
        return 0 <= lag <= 45_000
    earliest, latest = {1: (55, 65), 3: (175, 185), 20: (1195, 1205)}[delay]
    return earliest * 60_000 <= lag <= latest * 60_000


def clean_quote(q, ticker, deadline, where):
    fields(q, "status sent got qty expected minimum server path", where)
    before, after, server = q["sent"], q["got"], q["server"]
    require(after < deadline and after - before <= 5500, f"{where} late or slow")
    require(integer(server) and server % 1000 == 0 and
            max(before - 5000, after - 8000) <= server <= after + 1000, f"{where} HTTP time")
    require(units(q["minimum"]) and units(q["expected"]), f"{where} output units")
    require(q["minimum"] == 397 * q["expected"] // 400, f"{where} slippage floor")
    p = q["path"]
    require(type(p) is list and len(p) in (1, 2) and all(map(fingerprint, p)) and
            len(set(p)) == len(p) and (ticker != "WSOL" or len(p) == 1), f"{where} route")


def validate_visit(row, earlier, marker, pin, prior, observed):
    i = len(earlier)
    slot = OPEN + i * HOUR
    deadline = slot + WINDOW
    fields(marker, "index at pin prior", "marker")
    require(integer(marker["index"]) and marker["index"] == i and marker["pin"] == pin and
            marker["prior"] == prior, "marker chain")
    fields(row, "index start end marker quotes halted selection", "visit")
    require(integer(row["index"]) and i == row["index"] < 22, "wrong visit index")
    require(fingerprint(row["marker"]) and sha(encode(marker)) == row["marker"], "start receipt")
    require(all(integer(t) for t in (marker["at"], row["start"], row["end"])) and
            slot <= marker["at"] <= row["start"] < deadline and
            row["start"] <= row["end"] <= observed, "invalid visit clock")
    require(all(old is None or old["end"] <= marker["at"] for old in earlier), "overlapping visits")
    require(type(row["halted"]) is bool and type(row["quotes"]) is dict, "visit schema")
    work = agenda(i)
    require(set(row["quotes"]) == {f"{a}.{h}.{b}" for a, h, b in work}, "slot roster")
    denied = expired = False
    next_send = row["start"]
    for asset, h, branch in work:
        name = f"{asset}.{h}.{branch}"
        where = f"{i:02d} {name}"
        q = row["quotes"][name]
        require(type(q) is dict and type(q.get("status")) is str, f"{where} status")
        st = q["status"]
        buy = None
        if branch != "buy":
            origin = earlier[i-h] if h else row
            buy = price(origin, asset + ".0.buy")
            if buy is None:
                require(q == {"status": "absent_lot"}, f"{where} price without lot")
                continue
        if denied:
            require(q == {"status": "denied_stop"}, f"{where} activity after refusal")
            continue
        if st == "visit_end" or expired:
            require(q == {"status": "visit_end"} and row["end"] > deadline - 9000,
                    f"{where} premature end or continued requests")
            expired = True
            continue
        if st == "bad_lag":
            fields(q, "attempted status", where)
            at = q["attempted"]
            require(integer(at) and next_send <= at <= min(row["end"], deadline - 9000)
                    and not timely(buy, h, at), f"{where} unsupported time omission")
            next_send = at
            continue
        require(st == "ok" or st in ERRORS, f"{where} unknown outcome")
        require(all(integer(q.get(key)) for key in ("sent", "got", "qty")), f"{where} input types")
        required = 620_000 if branch == "buy" else buy[branch]
        require(q["qty"] == required, f"{where} wrong raw amount")
        sent, got = q["sent"], q["got"]
        require(next_send <= sent <= deadline - 9000 and sent <= got <= row["end"],
                f"{where} sequence, pace or window")
        require(timely(buy, h, sent), f"{where} sale lag")
        next_send = max(got, sent + 1250)
        if st == "ok":
            clean_quote(q, asset, deadline, where)
        else:
            fields(q, "status sent got qty", where)
            if st == "denied":
                denied = True
            else:
                require((st == "timeout") == (got >= deadline), f"{where} timeout classification")
                expired = st == "timeout"
    require(denied == row["halted"] and row["selection"] == pick(row), "refusal or selection mismatch")


def load_pinned(folder, pin, receipts, observed):
    """A prefix never reads later observations. Missing is admissible only after the window closes."""
    require(1 <= len(receipts) <= 22, "expected one to 22 visit digests")
    frozen_at = confirm_seal(folder, pin)
    require(frozen_at <= observed, "seal dated in the future")
    visits, states = [], []
    halt = False
    for i, expected in enumerate(receipts):
        start = folder / f"Start-{i:02d}.json"
        visit = folder / f"Visit-{i:02d}.json"
        if expected == "missing":
            require(not start.exists() and not visit.exists(), "interrupted or concealed visit")
            require(halt or OPEN + HOUR*i + WINDOW <= observed, "unclosed missing visit")
            visits.append(None)
            states.append("halted" if halt else "missing")
            continue
        require(not halt, "receipt after service refusal")
        result = public_record(visit, expected)
        marker = public_record(start, result.get("marker"))
        validate_visit(result, visits, marker, pin, receipts[:i], observed)
        visits.append(result)
        halt = result["halted"]
        states.append("refusal" if halt else "observed")
    for i in range(len(receipts), 22):
        if halt:
            require(not (folder / f"Start-{i:02d}.json").exists() and
                    not (folder / f"Visit-{i:02d}.json").exists(), "activity beyond a halted prefix")
        visits.append(None)
        states.append("halted" if halt else "outside_prefix")
    return frozen_at, visits, states


def inventory(visits, states):
    """Hashes are only compared, never emitted as addresses or used to obtain more quotes."""
    log, events, total, pair_sets = [], Counter(), 0, defaultdict(set)
    for i, (visit, state) in enumerate(zip(visits, states, strict=True)):
        record = dict(index=i, state=state, expected=len(agenda(i)), selection=pick(visit))
        if visit is None:
            events["visit_" + state] += record["expected"]
            record.update(sent=0, reasons={state: record["expected"]})
        else:
            quotes = visit["quotes"]
            count = sum("sent" in q for q in quotes.values())
            require(count <= 28, "visit request count")
            total += count
            reasons = Counter(q["status"] for q in quotes.values())
            events.update(reasons)
            for key, q in quotes.items():
                if q["status"] != "ok":
                    continue
                asset = key.split(".")[0]
                path = [asset] + (["WSOL"] if len(q["path"]) == 2 else []) + ["USDC"]
                for j, pool in enumerate(q["path"]):
                    pair_sets[pool].add((path[j], path[j+1]))
            record.update(sent=count, reasons=dict(reasons), start=visit["start"], end=visit["end"])
        log.append(record)
    require(total <= 580 and sum(events.values()) == 580, "total request accounting")
    return dict(agenda=580, sent=total, status=dict(events), visits=log,
                distinct_pools=len(pair_sets),
                conflicting_pool_pairs=sum(len(v) > 1 for v in pair_sets.values()))


def read_report(folder, pin, receipts, observed):
    frozen, visits, states = load_pinned(folder, pin, receipts, observed)
    picks = list(map(pick, visits))
    return dict(study="PIP-211", seal=pin, sealed_at=frozen, pins=list(receipts),
                complete_calendar="outside_prefix" not in states,
                all_visits_observed=all(s == "observed" for s in states),
                coverage=inventory(visits, states),
                results=calculate(visits, states, picks))


def main():
    require(sys.version_info[:2] == (3, 12) and sys.flags.isolated and sys.flags.no_site
            and sys.dont_write_bytecode and __debug__, "use Python 3.12 -B -I -S")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("seal")
    parser.add_argument("receipt", nargs="+")
    parser.add_argument("--save", metavar="NAME.json", help="new local report under new_route_review")
    args = parser.parse_args()
    inventory_file = STUDY.parents[1] / "pip-leap" / "architecture" / "depth" / "public-identities.json"
    require(sha(checked_bytes(inventory_file)) == INVENTORY, "different public inventory")
    report = read_report(STUDY, args.seal, args.receipt, time.time_ns() // 1_000_000)
    report["reader"] = {f: sha(checked_bytes(HERE / f)) for f in ("reader.py", "arithmetic.py")}
    body = encode(report)
    if args.save is not None:
        require(re.fullmatch("[A-Za-z][A-Za-z0-9_-]{0,55}[.]json", args.save), "unsafe report name")
        target = HERE / args.save
        require(target.resolve() == target, "invalid output path")
        with target.open("xb") as stream:
            stream.write(body)
        require(target.read_bytes() == body, "report write")
    print(json.dumps({"receipt": sha(body), "provided": len(args.receipt),
                      "sent": report["coverage"]["sent"], "primary": report["results"]["primary"]},
                     sort_keys=True))


if __name__ == "__main__":
    try:
        main()
    except (Refused, OSError) as exc:
        raise SystemExit(f"Review withheld. {exc}") from None
