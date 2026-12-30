"""Read-only sequence tape audit. Python standard library, no application imports.

Run with Python -B. Output is a single diagnostic JSON object on stdout.
The digest anchor is supplied out of band. Never use an unverified tape to
infer candidate selection, intended warnings, or subsequent performance.
"""
from collections import Counter
from decimal import Decimal
from hashlib import sha256
from pathlib import Path
import gzip
import json
import re
import sys

BASE = Path(__file__).resolve().parent.parent / "architecture" / "priority"
ANCHOR = "8992233a864fd21d76cced6e5bca184b0f47cd1f65afba268c53577c7be4cda6"
OFFER = set("i venue direct issuer revision program age buys sells volume surge momentum depth rejected apparent_risk price".split())
REPLY = set("lag drop revision proof safety route severity late".split())
ROOT = set("world cycle clock notice offers replies retry".split())
UNIVERSE = set(range(12))
MAX_LINE = 256 * 1024


def need(cond, msg):
    if not cond:
        raise ValueError(msg)


def unique(pairs):
    d = {}
    for k, v in pairs:
        need(k not in d, "duplicate JSON key")
        d[k] = v
    return d


def invalid_constant(_):
    raise ValueError("invalid numeric constant")


def number(s):
    need(len(s) <= 80, "oversized numeric literal")
    d = Decimal(s)
    need(d.is_finite() and abs(d.adjusted()) <= 100, "invalid numeric scale")
    return d


def loads(raw):
    return json.loads(raw.decode("utf-8", "strict"), object_pairs_hook=unique,
                      parse_float=number, parse_constant=invalid_constant)


def file_hash(path):
    digest = sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def index(x):
    return type(x) is int and x in UNIVERSE


def integer(x):
    return type(x) is int and -2**63 <= x < 2**63


def hist(c):
    return dict(sorted(c.items()))


def validate(row, n):
    need(type(row) is dict and row.keys() == ROOT, "wrong top-level fields")
    world, cycle0 = divmod(n, 120)
    w, c, t = (row[x] for x in ("world", "cycle", "clock"))
    need(integer(w) and integer(c) and integer(t), "clock or pair type")
    need((w, c) == (world, cycle0 + 1), "world-cycle gap, reorder or duplicate")
    notices, offers, replies, retry = (row[k] for k in ("notice", "offers", "replies", "retry"))
    need(type(notices) is list and all(index(x) for x in notices), "invalid notice")
    need(retry is None or index(retry), "invalid retry")
    need(type(offers) is list and type(replies) is dict, "offer or reply collection type")
    keyed = {}
    for o in offers:
        need(type(o) is dict and o.keys() == OFFER, "wrong offer fields")
        i = o["i"]
        need(index(i) and i not in keyed, "invalid or duplicate asset")
        keyed[i] = o
        need(type(o["venue"]) is str and o["venue"].strip() == o["venue"] and o["venue"], "venue")
        need(all(type(o[k]) is bool for k in ("direct","rejected","apparent_risk","surge")), "offer flag")
        need(all(integer(o[k]) for k in ("issuer","revision","program")), "identity code")
        need(all(integer(o[k]) or type(o[k]) is Decimal for k in
                 ("age","buys","sells","volume","momentum","depth","price")), "offer number")
    for k, r in replies.items():
        need(k in {str(i) for i in UNIVERSE}, "noncanonical reply key")
        need(type(r) is dict and r.keys() == REPLY, "wrong reply fields")
        need(all(type(r[f]) is bool for f in ("drop","revision","proof","route","safety")), "reply flag")
        need(all(integer(r[f]) or type(r[f]) is Decimal for f in ("lag","severity","late")), "reply number")
    return keyed


def digests(obj, path="lock"):
    if type(obj) is str and re.fullmatch("[0-9A-Fa-f]{64}", obj):
        yield path, obj.lower()
    if type(obj) is dict:
        for k, v in obj.items():
            yield from digests(v, path+"."+k)
    if type(obj) is list:
        for i, v in enumerate(obj):
            yield from digests(v, path+"."+str(i))


def tape_rows(path, digest):
    n = 0
    clock = None
    with gzip.open(path, "rb") as f:
        while True:
            raw = f.readline(MAX_LINE + 1)
            if not raw:
                break
            need(n < 2880 and len(raw) <= MAX_LINE, "excess row or row too large")
            digest.update(raw)
            try:
                row = loads(raw)
                keyed = validate(row, n)
                if n % 120:
                    need(row["clock"] == clock + 30, "non-30-second clock")
                clock = row["clock"]
            except (ValueError, TypeError, ArithmeticError, RecursionError) as err:
                raise ValueError(f"record {n + 1}: {err}") from err
            yield row, keyed
            n += 1
    need(n == 2880, f"expected 2880 records, got {n}")


def audit():
    lock_path = BASE / "tape-lock.json"
    path = BASE / "worlds.ndjson.gz"
    need(lock_path.stat().st_size <= 2**20, "oversized lock")
    need(path.stat().st_size <= 64 * 2**20, "oversized tape")
    raw_lock = lock_path.read_bytes()
    lock = loads(raw_lock)
    need(type(lock) is dict and set(lock) == {"inputs","plan","raw","rows","sources"}, "lock fields")
    need(integer(lock["rows"]) and lock["rows"] == 2880, "lock record count")
    hashes = {"lock":sha256(raw_lock).hexdigest(), "compressed":file_hash(path)}
    raw = sha256()
    counts, presence, breadth, labels = Counter(), Counter(), Counter(), Counter()
    for r, offers in tape_rows(path, raw):
        reply_ids = {int(k) for k in r["replies"]}
        counts["rows"] += 1
        counts["offers"] += len(offers)
        counts["replies"] += len(reply_ids)
        counts["notice_items"] += len(r["notice"])
        counts["duplicate_notice_items"] += len(r["notice"]) - len(set(r["notice"]))
        counts["retry_rows"] += r["retry"] is not None
        counts["retry_not_listed"] += r["retry"] is not None and r["retry"] not in offers
        counts["no_reply_record"] += len(offers.keys() - reply_ids)
        counts["reply_without_listing"] += len(reply_ids - offers.keys())
        presence[len(offers)] += 1
        locations = [o["venue"] for o in offers.values()]
        labels.update(locations)
        breadth[len(set(locations))] += 1
        for i, o in offers.items():
            counts["future_stamp"] += o["age"] < 0
            if i not in reply_ids:
                continue
            p = r["replies"][str(i)]
            counts["negative_lag"] += p["lag"] < 0
            counts["drop_flag"] += p["drop"]
            counts["revision_flag"] += p["revision"]
            counts["lag_ge_30"] += p["lag"] >= 30
            counts["age_plus_lag_gt_90"] += o["age"] + p["lag"] > 90
    hashes["raw"] = raw.hexdigest()
    anchor_matches = [k for k,v in hashes.items() if v == ANCHOR]
    bindings = {k: [name for name,v in digests(lock) if name in ("lock.raw","lock.inputs")
                    and v == h] for k,h in hashes.items() if k != "lock"}
    if not any(bindings.values()):
        bindings = {k:[name for name,v in digests(lock) if v == h]
                    for k,h in hashes.items() if k != "lock"}
    need(len(anchor_matches) == 1, f"anchor mismatch {hashes}")
    need(any(bindings.values()), f"no matching lock digest for tape {hashes}")
    for field in ("inputs","raw"):
        expected = lock[field]
        if type(expected) is str and re.fullmatch("[a-fA-F0-9]{64}", expected):
            need(expected.lower() in (hashes["raw"],hashes["compressed"]), f"unbound digest {field}")
    need(file_hash(path) == hashes["compressed"], "tape changed during verification")
    need(file_hash(lock_path) == hashes["lock"], "lock changed during verification")
    return {"scope":"tape structure only", "sha256":hashes, "anchor":anchor_matches,
            "bindings":bindings, "totals":hist(counts), "offers_per_cycle":hist(presence),
            "distinct_input_dex":hist(breadth), "venue_rows":hist(labels)}


if __name__ == "__main__":
    try:
        print(json.dumps(audit(), separators=(",",":")))
    except (OSError, ArithmeticError, ValueError, TypeError, EOFError, RecursionError) as exc:
        print("FAILED", str(exc), file=sys.stderr)
        sys.exit(1)
