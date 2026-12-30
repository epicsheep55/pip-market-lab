"""One-claim, operator-only public comparison. Status is offline."""
from email.utils import parsedate_to_datetime, format_datetime
from pathlib import Path
import hashlib
import http.client
import json
import os
import re
import ssl
import sys
import time

HERE = Path(__file__).resolve().parent
LAB = HERE.parents[1]
CATALOG = HERE.parent / "solana_catalog"
CLOCK = LAB / "router_clock"
sys.path.insert(0, str(HERE))
from compare import SOURCE, REVIEW, LIMIT, Reject, compare, parse, require, validate

HOST = "api.dexscreener.com"
PATH_HASH = "3cbefe7233f8d348c76943b680f3b9ce800b29069eec280b5a6feddccc3392ea"
SEAL = "582ea55b23b35fcb8b1abdeecdfc980d771081c6a700f6932b0d270184acc7d2"
STOPS = set(("restricted http content_type encoding size transport timeout clock clock_busy "
             "clock_denied clock_window headers date age future stale duplicate_key number "
             "nonfinite json shape invalid").split())
METHOD = ("Plan.md", "compare.py", "visit.py", "tests.py", "preflight.py",
          "FirstComparison.txt", "FirstPlan.md", "independent/Challenge.md",
          "independent/verify.py", "independent/challenge.py", "independent/Review.md",
          "independent/First.json", "independent/Tests.json")


def digest(b):
    return hashlib.sha256(b).hexdigest()


def encode(obj):
    return (json.dumps(obj, allow_nan=False, sort_keys=True, separators=(",", ":"),
                       ensure_ascii=True) + "\n").encode("ascii")


def now():
    return time.time_ns() // 1_000_000


def tick():
    return time.monotonic_ns() // 1_000_000


def read(p):
    require(p.resolve() == p and p.is_file() and p.is_relative_to(LAB), "file")
    return p.read_bytes()


def save(name, obj):
    path = HERE / name
    require(path.parent == HERE and path.resolve() == path, "path")
    data = encode(obj)
    with path.open("xb") as f:
        f.write(data)
        f.flush()
        os.fsync(f.fileno())
    require(read(path) == data, "file")
    return digest(data)


def sample():
    source = read(CATALOG / "Snapshot.json")
    verified = read(CATALOG / "independent/Verified.json")
    require(digest(source) == SOURCE and digest(verified) == REVIEW, "source")
    s, v = parse(source), parse(verified)
    require(s["experiment"] == "PIP-237" and s["status"] == "two_pages" and
            s["research_only"] is True and s["eligible_to_trade"] is False and
            s["row_time_verified"] is False and v["summary_sha256"] == SOURCE and
            v["result"] == "verified_summary_only" and v["shortlisted"] == 20, "sample")
    return validate(s["shortlist"]), s["complete_ms"]


def route(leads):
    path = "/tokens/v1/solana/" + ",".join(r["mint"] for r in validate(leads))
    require(digest(path.encode("ascii")) == PATH_HASH, "route")
    return path


def inputs():
    return {name: digest(read(HERE / name)) for name in METHOD}


def frozen(pin):
    raw = read(HERE / "Freeze.json")
    require(digest(raw) == pin, "pin")
    f = parse(raw)
    leads, completed = sample()
    require(type(f["freeze_ms"]) is int and completed <= f["freeze_ms"] <= now(), "clock")
    require(raw == encode(dict(experiment="PIP-244", source_sha256=SOURCE, clock_sha256=SEAL,
                               inputs=inputs(), freeze_ms=f["freeze_ms"])), "lock")
    route(leads)
    return leads, f["freeze_ms"]


def guard():
    require(digest(read(CLOCK / "Seal.json")) == SEAL, "clock")
    for i in range(22):
        start, receipt = CLOCK / f"Start-{i:02d}.json", CLOCK / f"Visit-{i:02d}.json"
        if not start.exists() and not receipt.exists():
            continue
        require(start.is_file() and receipt.is_file(), "clock_busy")
        raw = read(start)
        marker, entry = parse(raw), parse(read(receipt))
        require(marker["pin"] == SEAL and marker["index"] == entry["index"] == i and
                entry["marker"] == digest(raw), "clock")
        require(entry["halted"] is False and
                not any(r["status"].startswith("denied") for r in entry["quotes"].values()),
                "clock_denied")


def window(epoch):
    require(not 9 <= (epoch // 60_000) % 60 <= 22, "clock_window")


def metadata(dates, ages, sent, received, end, elapsed):
    require(0 <= received - sent <= 20_000 and 0 <= elapsed <= 20_000 and
            abs(elapsed - (received - sent)) <= 1000 and received <= end <= sent + 25_000, "clock")
    require(len(dates) == 1 and len(ages) <= 1, "headers")
    try:
        dt = parsedate_to_datetime(dates[0])
        require(len(dates[0]) == 29 and format_datetime(dt, usegmt=True) == dates[0], "date")
        origin = int(dt.timestamp()) * 1000
    except Reject:
        raise
    except (ValueError, TypeError, OverflowError, OSError):
        raise Reject("date") from None
    require(not ages or (re.fullmatch(r"0|[1-9][0-9]?", ages[0]) and int(ages[0]) <= 90), "age")
    age = int(ages[0]) if ages else None
    require(origin <= sent + 5000, "future")
    effective = min(origin, sent - (age or 0) * 1000)
    require(end - effective <= 120_000, "stale")
    return dict(sent_ms=sent, received_ms=received, complete_ms=end, elapsed_ms=elapsed,
                date_ms=origin, age_seconds=age, effective_ms=effective)


def body(response, deadline):
    require(response.status not in (401, 402, 403, 407, 418, 429, 451)
            and not 300 <= response.status < 400, "restricted")
    require(response.status == 200, "http")
    h = response.headers
    for k in ("Location", "Retry-After", "WWW-Authenticate", "Proxy-Authenticate",
              "Content-Range", "Refresh"):
        require(not h.get_all(k, []), "restricted")
    for k in ("RateLimit-Remaining", "X-RateLimit-Remaining"):
        for v in h.get_all(k, []):
            require(re.fullmatch(r"[1-9][0-9]{0,10}", v), "restricted")
    require(len(h.get_all("Content-Type", [])) == 1 and
            h.get_content_type() == "application/json" and
            h.get_content_charset() in (None, "utf-8", "utf8"), "content_type")
    require(h.get_all("Content-Encoding", []) in ([], ["identity"]), "encoding")
    transfer = h.get_all("Transfer-Encoding", [])
    length = h.get_all("Content-Length", [])
    require(transfer in ([], ["chunked"]), "encoding")
    if length:
        require(not transfer and len(length) == 1 and re.fullmatch("[1-9][0-9]{0,6}", length[0])
                and int(length[0]) <= LIMIT, "size")
    raw = bytearray()
    while True:
        require(tick() <= deadline, "timeout")
        chunk = response.read1(min(65_536, LIMIT + 1 - len(raw)))
        if not chunk:
            break
        raw.extend(chunk)
        require(len(raw) <= LIMIT, "size")
    require(raw and (not length or len(raw) == int(length[0])), "size")
    return bytes(raw), h.get_all("Date", []), h.get_all("Age", [])


def fetch(leads):
    path = route(leads)
    deadline = tick() + 18_000
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    context.load_default_certs(ssl.Purpose.SERVER_AUTH)
    connection = http.client.HTTPSConnection(HOST, timeout=5, context=context)
    try:
        connection.request("GET", path, headers={"Accept": "application/json",
                                                 "Accept-Encoding": "identity"})
        return body(connection.getresponse(), deadline)
    finally:
        connection.close()


def observe(leads, pin, claim_hash, claim_time, reader, interlock, epoch, counter):
    result = dict(experiment="PIP-244", freeze_sha256=pin, claim_sha256=claim_hash,
                  source_sha256=SOURCE, attempts=0, research_only=True, eligible_to_trade=False,
                  approved=0, row_time_verified=False, status="stopped", reason=None,
                  comparison=None, transport=None)
    try:
        interlock()
        sent = epoch()
        window(sent)
        require(sent >= claim_time, "clock")
        before = counter()
        result["attempts"] = 1
        raw, dates, ages = reader(leads)
        received = epoch()
        elapsed = counter() - before
        report = compare(leads, parse(raw))
        fingerprint = digest(raw)
        interlock()
        end = epoch()
        total = counter() - before
        require(elapsed <= total <= 25_000 and abs(total - (end - sent)) <= 1000, "clock")
        timing = metadata(dates, ages, sent, received, end, elapsed)
        timing.update(bytes=len(raw), body_sha256=fingerprint)
        result.update(status="measured", comparison=report, transport=timing)
    except Reject as e:
        result["reason"] = str(e) if str(e) in STOPS else "invalid"
    except TimeoutError:
        result["reason"] = "timeout"
    except (OSError, http.client.HTTPException):
        result["reason"] = "transport"
    except Exception:
        result["reason"] = "invalid"
    return result


def used():
    return any((HERE / n).exists() for n in ("Claim.json", "Observation.json"))


def collect(pin, clearance):
    require(clearance == "--public-clear", "clearance")
    leads, freeze_time = frozen(pin)
    guard()
    require(not used(), "claimed")
    claimed = now()
    window(claimed)
    require(claimed >= freeze_time, "clock")
    marker = save("Claim.json", dict(pin=pin, claimed_ms=claimed))
    result = observe(leads, pin, marker, claimed, fetch, guard, now, tick)
    frozen(pin)
    require(digest(read(HERE / "Claim.json")) == marker, "claim")
    saved = save("Observation.json", result)
    print("observation", saved, result["status"], result["attempts"], result["reason"])
    if result["comparison"] is not None:
        print(encode(result["comparison"]["counts"]).decode("ascii").strip())


def runtime():
    require(sys.version_info[:2] == (3, 12) and sys.flags.isolated and sys.flags.no_site
            and sys.dont_write_bytecode and __debug__, "python")


def main(args):
    runtime()
    if len(args) == 2 and args[0] == "status":
        frozen(args[1])
        guard()
        print("offline", "claimed" if used() else "unused",
              "reserved" if 9 <= now() // 60_000 % 60 <= 22 else "unreserved")
    elif len(args) == 3 and args[0] == "collect":
        collect(*args[1:])
    else:
        raise Reject("usage")


if __name__ == "__main__":
    try:
        main(sys.argv[1:])
    except Exception as e:
        print("stopped", str(e) if isinstance(e, Reject) else "local_integrity")
        sys.exit(1)
