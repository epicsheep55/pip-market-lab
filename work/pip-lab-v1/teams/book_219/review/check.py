"""PIP-219 independent, offline validation of synthetic or captured observations."""
from collections import Counter
from datetime import UTC, datetime, timedelta
from fractions import Fraction as F
from hashlib import sha256
import json
from pathlib import Path
import re
import runpy
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
CLOCKS = ("0030", "0430", "0830", "1230", "1630", "2030")
BUDGETS = ("3100", "0.62")
EPOCH = datetime(1970, 1, 1, tzinfo=UTC)
TOLERANCE = F(1, 10**20)
SEAL_SHA = "73eb0a2b502cb79b3461cbc3f2c3df5f8d5a45bfd11e98f064bcf41c3a078b93"
PINS = {"Method.md": "df7ebac9d110f1aa6b866572246d20c472f1e16a50608caba0919f959f44bc27",
        "reference.py": "8b05c6dae9e200afbedf7b767e66b09cd84dced0f49b9b28dd1790826f700ed1"}


def require(valid, reason):
    if not valid:
        raise ValueError(reason)


def pairs_to_dict(pairs):
    result = dict(pairs)
    require(len(result) == len(pairs), "duplicate JSON key")
    return result


def reject_special(token):
    raise ValueError("nonfinite JSON number")


def block_network(event, args):
    if event.startswith("socket."):
        raise RuntimeError("offline review refuses network activity")


sys.addaudithook(block_network)


def read(path):
    require(path.is_file() and not path.is_symlink(), "missing or linked evidence file")
    raw = path.read_bytes()
    return json.loads(raw, object_pairs_hook=pairs_to_dict, parse_constant=reject_special), sha256(raw).hexdigest()


def verify_pins():
    seal, digest = read(HERE / "ReferenceSeal.json")
    require(digest == SEAL_SHA and seal["sha256"] == PINS, "arithmetic seal mismatch")
    for filename, digest in PINS.items():
        require(sha256((HERE / filename).read_bytes()).hexdigest() == digest,
                "arithmetic changed after freeze")


verify_pins()
REF = runpy.run_path(str(HERE / "reference.py"))
RULES = REF["archived_rules"]()
NAMES = REF["NAMES"]
Book = REF["Book"]
measure = REF["priced_or_reason"]


def clock(token):
    require(token in CLOCKS, "unexpected observation clock")
    return datetime(2026, 12, 29, int(token[:2]), 30, tzinfo=UTC)


def utc(text):
    require(type(text) is str and text.endswith(("Z", "+00:00")), "UTC stamp required")
    stamp = datetime.fromisoformat(text)
    require(stamp.utcoffset() == timedelta(0), "UTC offset mismatch")
    return stamp


def eligible(record):
    t0 = clock(record["slot"])
    t1 = t0 + timedelta(minutes=5)
    start, end = utc(record["start"]), utc(record["end"])
    require(t0 <= start <= end < t1, "capture outside window")
    date = utc(record["http_date"])
    age = record["age"]
    require(age is None or (type(age) is int and 0 <= age <= 15), "invalid cache age")
    data = record["data"]
    require(type(data) is dict and type(data.get("time")) is int, "exchange timestamp missing")
    require(type(data.get("sequence")) is str and re.fullmatch(r"[0-9]{1,24}", data["sequence"]),
            "invalid sequence")
    when = EPOCH + timedelta(milliseconds=data["time"])
    require(t0 <= when < t1, "exchange time outside window")
    earliest, latest = start - timedelta(seconds=15), end + timedelta(seconds=2)
    require(earliest <= date <= latest and earliest <= when <= latest,
            "stale or future observation")
    book = Book(data, RULES[record["asset"]])
    book.observed_ms = data["time"]
    return book


def verified_freeze():
    lock, digest = read(ROOT / "Freeze.json")
    require(lock["study"] == "PIP-219" and utc(lock["utc"]) < clock(CLOCKS[0]),
            "missing pre-observation lock")
    require(lock["inputs"] == {"kucoin_rules.json": REF["RULE_SHA"],
                               "kucoin_quotes.json": REF["RATE_SHA"]}, "input lock mismatch")
    for filename in ("Plan.md", "study.py", "records.py", "collect.py", "report.py",
                     "check_local.py", "Synthetic.json", "review/check.py"):
        file = ROOT / filename
        require(file.is_file() and not file.is_symlink()
                and sha256(file.read_bytes()).hexdigest() == lock["files"][filename],
                "frozen code or synthetic input changed")
    return digest


def real_identity(record, token, name, started, ended):
    expected = "/api/v1/market/orderbook/level2_20?symbol=" + name + "-USDT"
    require((record["slot"], record["asset"], record["host"], record["path"], record["method"])
            == (token, name, "api.kucoin.com", expected, "GET"), "observation identity")
    start, end = utc(record["start"]), utc(record["end"])
    require(started <= start <= end <= ended and start <= clock(token) + timedelta(seconds=285),
            "capture started late or outside seal")
    if record["sent"] is not None:
        sent = utc(record["sent"])
        require(start <= sent <= end and sent < clock(token) + timedelta(minutes=5),
                "invalid send stamp")
    if record["state"] == "stopped":
        require("raw" not in record and "data" not in record and bool(record["reason"]),
                "invalid stop evidence")
        return
    require(record["sent"] is not None and record["status"] == 200, "missing successful status")


def check_public_body(record):
    require(record["status"] == 200, "unsuccessful public body")
    body = record["raw"].encode("ascii")
    require(0 < len(body) == record["bytes"] <= 16384 and sha256(body).hexdigest() == record["sha256"],
            "body digest mismatch")
    doc = json.loads(body, object_pairs_hook=pairs_to_dict, parse_constant=reject_special)
    require(doc == {"code": "200000", "data": record["data"]}
            and set(record["data"]) == {"asks", "bids", "sequence", "time"},
            "body and extracted levels differ")
    for side in ("asks", "bids"):
        levels = doc["data"][side]
        require(type(levels) is list and len(levels) <= 20, "invalid public side")
        for level in levels:
            require(type(level) is list and len(level) == 2 and
                    all(type(x) is str and re.fullmatch(r"(?:0|[1-9][0-9]{0,15})(?:\.[0-9]{1,18})?", x)
                        for x in level), "malformed public price or size")
    if record["state"] == "excluded":
        try:
            eligible(record)
        except ValueError:
            require(bool(record["reason"]), "exclusion reason missing")
        else:
            raise ValueError("usable book excluded")
    else:
        require(record["state"] == "valid" and record["reason"] is None, "invalid usable state")


def sealed_records(directory, freeze, cutoff):
    records, digests, interrupted = {}, {}, None
    previous = last_seal = None
    terminal = False
    if directory.exists():
        require(directory.is_dir() and not directory.is_symlink() and not directory.is_junction()
                and {p.name for p in directory.iterdir()} <= set(CLOCKS) | {"VenueBlocked.json"},
                "unexpected capture directory")
    for token in CLOCKS:
        parent = directory / token
        if not parent.exists():
            continue
        require(not terminal and parent.is_dir() and not parent.is_symlink() and not parent.is_junction(),
                "clock after terminal event or linked clock")
        seal = parent / "End.json"
        if not seal.exists():
            terminal, interrupted = True, token
            continue
        start, start_hash = read(parent / "Begin.json")
        end, end_hash = read(seal)
        require(start["slot"] == end["slot"] == token and start["public_clear"] is True
                and start["freeze"] == freeze and start["previous"] == previous
                and end["begin"] == start_hash, "broken observation chain")
        claimed, sealed = utc(start["utc"]), utc(end["utc"])
        require(clock(token) <= claimed < clock(token) + timedelta(minutes=5)
                and claimed <= sealed <= cutoff and (last_seal is None or claimed >= last_seal),
                "invalid clock envelope")
        mapping = end["files"]
        prefix = NAMES[:len(mapping)]
        require(type(mapping) is dict and set(mapping) == set(prefix)
                and {p.name for p in parent.iterdir()} ==
                {"Begin.json", "End.json"} | {a + ".json" for a in prefix}, "incomplete sealed slot")
        digests[token + "/Begin"] = start_hash
        digests[token + "/End"] = end_hash
        for i, name in enumerate(prefix):
            require(not terminal, "record after stop")
            record, digest = read(parent / (name + ".json"))
            require(digest == mapping[name], "changed capture")
            real_identity(record, token, name, claimed, sealed)
            require(record["gap_ns"] is None if not i else record["gap_ns"] >= 1_500_000_000,
                    "invalid monotonic spacing")
            records[token, name] = record
            digests[token + "/" + name] = digest
            terminal = record["state"] == "stopped"
        status = "stopped" if terminal else "complete" if len(prefix) == len(NAMES) else "window_closed"
        require(end["status"] == status, "slot status mismatch")
        if status == "window_closed":
            require(sealed > clock(token) + timedelta(seconds=285), "early closure")
        previous, last_seal = end_hash, sealed
    denied = directory / "VenueBlocked.json"
    if denied.exists():
        blocked, digest = read(denied)
        when = utc(blocked["utc"])
        require(blocked["freeze"] == freeze and blocked["previous"] == previous
                and (last_seal is None or when >= last_seal) and when <= cutoff, "denial chain")
        digests["VenueBlocked"] = digest
    return records, digests, interrupted


def records_for(synthetic, published):
    records, digests = {}, {}
    if synthetic:
        require(type(published["books"]) is list, "missing synthetic observations")
        for record in published["books"]:
            key = record["slot"], record["asset"]
            require(key[0] in CLOCKS and key[1] in NAMES and key not in records,
                    "unexpected or duplicate synthetic book")
            records[key] = record
        return records, digests, None
    cutoff = utc(published["as_of"])
    freeze = verified_freeze()
    require(published["study"] == "PIP-219" and published["freeze"] == freeze
            and published["inputs"] == {"kucoin_rules.json": REF["RULE_SHA"],
                                        "kucoin_quotes.json": REF["RATE_SHA"]}
            and published["orders"] == published["confirmed_fills"] == 0
            and cutoff <= datetime.now(UTC), "final metadata mismatch")
    return sealed_records(ROOT / "captures", freeze, cutoff)


def inventory(records, digests, interrupted, cutoff, directory):
    """Classify all scheduled opportunities without filling gaps or using the lead's grid."""
    denied_at = None
    if "VenueBlocked" in digests:
        marker, digest = read(directory / "VenueBlocked.json")
        require(digest == digests["VenueBlocked"], "changed venue notice")
        denied_at = utc(marker["utc"])
    labels, grid = {}, []
    head = halt = None
    for token in CLOCKS:
        left = clock(token)
        right = left + timedelta(minutes=5)
        present = [records[token, name] for name in NAMES if (token, name) in records]
        if token == interrupted:
            kind = halt = "interrupted"
        elif token + "/End" in digests:
            head = digests[token + "/End"]
            if present and present[-1]["state"] == "stopped":
                kind, halt = "stopped", present[-1]["reason"]
            else:
                kind = "complete" if len(present) == len(NAMES) else "window_closed"
        elif halt is not None:
            kind = "after_stop"
        elif denied_at is not None and denied_at < right:
            kind = "venue_blocked"
        else:
            kind = "pending" if cutoff < left else "missed" if cutoff >= right else "open"
        labels[token] = kind
        for asset in NAMES:
            line = dict(slot=token, asset=asset,
                        state="after_stop" if kind == "stopped" else kind, request_attempt=None)
            if (token, asset) in records:
                src = records[token, asset]
                line.update({k: src[k] for k in ("state", "reason", "start", "end")})
                line.update(request_attempt=src["sent"] is not None, http_status=src["status"],
                            record_sha256=digests[token + "/" + asset])
                if src["state"] != "stopped":
                    data = src["data"]
                    line.update(exchange_ms=data["time"], sequence=data["sequence"],
                                http_date=src["http_date"], age=src["age"],
                                ask_levels=len(data["asks"]), bid_levels=len(data["bids"]),
                                body_sha256=src["sha256"])
            grid.append(line)
    if denied_at is not None:
        halt = "venue_blocked"
    require(len(grid) == 42, "incomplete opportunity grid")
    return dict(clocks=labels, grid=grid, head=head, halt=halt,
                valid=sum(r["state"] == "valid" for r in grid),
                request_attempts=sum(r["request_attempt"] is True for r in grid),
                unknown_attempts=interrupted is not None)


def rebuild(records, synthetic):
    books, states = {}, {}
    terminal = False
    for token in CLOCKS:
        states[token] = {}
        last_end = None
        for name in NAMES:
            key = token, name
            if key not in records:
                states[token][name] = "missing"
                continue
            require(not terminal, "observation after stop")
            record = records[key]
            require(record["slot"] == token and record["asset"] == name, "mislabeled observation")
            state = record["state"]
            require(state in ("valid", "excluded", "stopped"), "unknown record state")
            states[token][name] = state
            terminal = state == "stopped"
            if state != "stopped":
                check_public_body(record)
            if state == "valid":
                books[key] = eligible(record)
            if not synthetic and record.get("start") and record.get("end"):
                start, end = utc(record["start"]), utc(record["end"])
                if last_end is not None:
                    require(start - last_end >= timedelta(milliseconds=1500),
                            "overlapping or closely spaced real observations")
                last_end = end
    return books, states


def rebuild_rows(books):
    for i, token in enumerate(CLOCKS):
        for name in NAMES:
            for budget in BUDGETS:
                first = books.get((token, name))
                for horizon in ("now", "4h"):
                    if horizon == "4h" and i == len(CLOCKS) - 1:
                        continue
                    exit_slot = token if horizon == "now" else CLOCKS[i + 1]
                    last = books.get((exit_slot, name))
                    row = measure(budget, RULES[name], first, last)
                    row["exit_slot"] = exit_slot
                    if "spent" in row:
                        row["buy_vwap"] = row["spent"] / row["q"]
                        row["buy_total_bp"] = 10 + F(1001, 1000) * row["buy_bp"]
                        row["buy_within_10bp"] = row["buy_bp"] <= 10
                        row["buy_within_20bp"] = row["buy_total_bp"] <= 20
                    if row["status"] == "priced":
                        row["sell_vwap"] = row["gross"] / row["q"]
                        row["sell_total_bp"] = 10 + F(999, 1000) * row["sell_bp"]
                        row["sell_within_10bp"] = row["sell_bp"] <= 10
                        row["sell_within_20bp"] = row["sell_total_bp"] <= 20
                        row["within_20bp"] = max(row["buy_total_bp"], row["sell_total_bp"]) <= 20
                        row["exit_cash"] = F(budget) + row["net"]
                        row["total_fees"] = row["buy_fee"] + row["sell_fee"]
                        row["elapsed_ms"] = last.observed_ms - first.observed_ms
                    yield (token, name, budget, horizon), row


def same_number(text, target):
    if type(text) is not str or not re.fullmatch(r"-?[0-9]{1,160}(?:\.[0-9]{1,160})?(?:[eE][+-]?[0-9]{1,3})?", text):
        return False
    return abs(F(text) - target) <= TOLERANCE


def inspect_row(key, actual, expected):
    label = " ".join(key)
    count = 0
    for field, target in expected.items():
        observed = actual.get(field)
        if type(target) is F:
            valid = same_number(observed, target)
        else:
            valid = type(observed) is type(target) and observed == target
        require(valid, label + " mismatch in " + field)
        count += 1
    if expected["status"] != "priced":
        for field in ("net", "net_fixed", "recovered", "exit_cash", "mark_change", "gross",
                      "within_10bp", "within_20bp", "sell_bp", "sell_total_bp", "sell_fee"):
            require(actual.get(field) is None, label + " unsupported " + field)
        if "q" not in expected:
            require(actual.get("q") is None, label + " unsupported quantity")
        if "spent" not in expected:
            for field in ("spent", "buy_bp", "buy_total_bp", "buy_fee", "cash_left"):
                require(actual.get(field) is None, label + " unsupported " + field)
    return count


def distribution(values):
    ordered = sorted(values)
    n = len(ordered)
    if not n:
        return None
    middle = (ordered[n // 2] + ordered[(n - 1) // 2]) / 2
    return {"min": ordered[0], "median": middle, "max": ordered[-1]}


def group_summary(group):
    counts = Counter(v["status"] for v in group.values())
    priced = {k: v for k, v in group.items() if v["status"] == "priced"}
    positives = {k: v["net"] for k, v in priced.items() if v["net"] > 0}
    largest = None
    if positives:
        token, coin = min(positives, key=lambda k: (-positives[k], k))
        largest = {"slot": token, "asset": coin, "net": positives[token, coin]}
    out = {
        "statuses": dict(counts), "priced": len(priced), "planned": len(group),
        "unpriced": len(group) - len(priced),
        "priced_both_within_10bp": sum(x["within_10bp"] for x in priced.values()),
        "priced_both_within_20bp": sum(x["within_20bp"] for x in priced.values()),
        "positive": len(positives), "negative": sum(x["net"] < 0 for x in priced.values()),
        "flat": sum(x["net"] == 0 for x in priced.values()),
        "positive_after_fixed": sum(x["net_fixed"] > 0 for x in priced.values()),
        "largest_gain": largest, "positive_without_largest": len(positives) - int(bool(positives)),
    }
    keys = ("spent", "cash_left", "recovered", "spread_cost", "impact_cost", "total_fees",
            "mark_change", "net", "net_fixed")
    out["cash"] = {field: distribution(v[field] for v in priced.values()) for field in keys}
    failed = any(counts[reason] for reason in ("base_limit", "buy_value_limit", "sell_value_limit"))
    for side in ("buy", "sell"):
        p = side + "_"
        subset = {k: v for k, v in group.items() if p + "bp" in v}
        excess = sum(v[p + "bp"] > 10 for v in subset.values())
        failed = failed or bool(excess)
        worst = None
        if subset:
            token, coin = min(subset, key=lambda k: (-subset[k][p + "bp"], k))
            worst = {"slot": token, "asset": coin, "exit_slot": subset[token, coin]["exit_slot"]}
        out[side] = {
            "measured": len(subset), "unmeasured": len(group) - len(subset),
            "over_10bp": excess, "worst": worst,
            "over_20bp_with_fee": sum(v[p + "total_bp"] > 20 for v in subset.values()),
            "multiple_levels": sum(v[p + "levels"] > 1 for v in subset.values()),
        }
        for suffix in ("bp", "half_bp", "impact_bp", "total_bp"):
            out[side][suffix] = distribution(v[p + suffix] for v in subset.values())
    out["uniform_screen"] = ("disproved" if failed else "unresolved" if out["unpriced"]
                             else "within_visible_sample")
    return out


def aggregate(by_group):
    result = {}
    for horizon in ("now", "4h"):
        large, small = (by_group[budget, horizon] for budget in BUDGETS)
        matched = [k for k in large.keys() & small.keys()
                   if large[k]["status"] == small[k]["status"] == "priced"]
        delta = {"n": len(matched)}
        for field in ("buy_bp", "sell_bp"):
            delta[field] = distribution(large[k][field] - small[k][field] for k in matched)
        result[horizon] = {"3100": group_summary(large), "0.62": group_summary(small),
                           "paired_large_minus_small": delta}
    return result


def inspect_summary(actual, expected, path="summary"):
    if type(expected) is dict:
        require(type(actual) is dict and set(actual) == set(expected), path + " keys differ")
        return sum(inspect_summary(actual[k], v, path + "/" + k) for k, v in expected.items())
    if type(expected) is list:
        require(type(actual) is list and len(actual) == len(expected), path + " length differs")
        return sum(inspect_summary(actual[i], v, path + "/" + str(i)) for i, v in enumerate(expected))
    if type(expected) is F:
        equal = same_number(actual, expected)
    else:
        equal = type(expected) is type(actual) and actual == expected
    require(equal, path + " mismatch")
    return 1


def reconcile(books, rows):
    require(type(rows) is list and len(rows) == 154, "expected 154 immediate and adjacent-clock rows")
    supplied = {}
    for row in rows:
        key = row["slot"], row["asset"], row["budget"], row["horizon"]
        require(key not in supplied, "duplicate result key")
        supplied[key] = row
    grouped, detail = {}, {}
    compared = 0
    for key, baseline in rebuild_rows(books):
        require(key in supplied, "missing result for " + " ".join(key))
        compared += inspect_row(key, supplied.pop(key), baseline)
        detail.setdefault(key[2:], {})[key[:2]] = baseline
        group = grouped.setdefault(key[2] + " " + key[3],
                                   dict(rows=0, statuses=Counter(), within_10bp=0,
                                        within_20bp=0, multiple_levels_either_side=0,
                                        positive_net=0, positive_net_fixed=0))
        group["rows"] += 1
        group["statuses"][baseline["status"]] += 1
        if baseline["status"] == "priced":
            group["within_10bp"] += int(baseline["within_10bp"])
            group["within_20bp"] += int(baseline["within_20bp"])
            group["positive_net"] += int(baseline["net"] > 0)
            group["positive_net_fixed"] += int(baseline["net_fixed"] > 0)
            group["multiple_levels_either_side"] += int(max(baseline["buy_levels"], baseline["sell_levels"]) > 1)
    require(not supplied, "unexpected result key")
    return compared, grouped, aggregate(detail)


def run(synthetic):
    published, digest = read(ROOT / ("Synthetic.json" if synthetic else "Final.json"))
    observations, captures, interrupted = records_for(synthetic, published)
    books, states = rebuild(observations, synthetic)
    inventory_fields = 0
    if not synthetic:
        cutoff = utc(published["as_of"])
        expected = inventory(observations, captures, interrupted, cutoff, ROOT / "captures")
        require(expected["halt"] or expected["clocks"]["2030"] == "complete"
                or cutoff >= clock("2030") + timedelta(minutes=5), "premature final review")
        inventory_fields = inspect_summary(published["inventory"], expected, "inventory")
    fields, results, expected_summary = reconcile(books, published["rows"])
    summary_fields = inspect_summary(published["summary"], expected_summary)
    for horizon in ("now", "4h"):
        for budget in BUDGETS:
            results[budget + " " + horizon]["uniform_screen"] = expected_summary[horizon][budget]["uniform_screen"]
    states_total = Counter(s for entries in states.values() for s in entries.values())
    require(sum(states_total.values()) == 42 and states_total["valid"] == len(books),
            "observation coverage mismatch")
    priced = sum(group["statuses"]["priced"] for group in results.values())
    return {
        "mode": "synthetic" if synthetic else "offline review of saved captures",
        "scope": "Checks rows and usable data only. No confirmation of orders, economic access or gains.",
        "result_sha256": digest, "capture_sha256": captures,
        "unsealed_slot_ignored": interrupted, "operator_review_needed": interrupted is not None,
        "code_sha256": {f: sha256((HERE / f).read_bytes()).hexdigest()
                        for f in ("check.py", "ReferenceSeal.json", "reference.py")},
        "rule_sha256": REF["RULE_SHA"], "rate_sha256": REF["RATE_SHA"],
        "python": sys.version.split()[0], "observations": states, "states": states_total,
        "expected_rows": 154, "fully_priced": priced, "unpriced": 154 - priced,
        "fields_compared": fields, "summary_fields_compared": summary_fields,
        "inventory_fields_compared": inventory_fields,
        "differences": 0, "absolute_error_limit": "1e-20",
        "groups": results, "network_requests": 0, "orders": 0,
    }


def write_once(path, receipt):
    if path.exists():
        prior, _ = read(path)
        prior.pop("checked_utc")
        require(receipt == prior, "existing receipt differs. Preserve it and review the change.")
        return
    report = dict(receipt, checked_utc=datetime.now(UTC).isoformat())
    with path.open("x", encoding="utf-8", newline="\n") as out:
        json.dump(report, out, indent=2, sort_keys=True)
        out.write("\n")


if __name__ == "__main__":
    require(sys.version_info[:2] == (3, 12) and sys.flags.isolated and sys.flags.no_site
            and sys.dont_write_bytecode and not sys.flags.optimize, "Use Python 3.12 -B -I -S")
    require(sys.argv[1:] in ([], ["--synthetic"]), "usage: check.py [--synthetic]")
    synthetic = "--synthetic" in sys.argv
    receipt = run(synthetic)
    name = "SyntheticMatch.json" if synthetic else "Match.json"
    write_once(HERE / name, receipt)
    print(json.dumps({"receipt": name, "states": receipt["states"],
                      "unsealed_slot_ignored": receipt["unsealed_slot_ignored"],
                      "operator_review_needed": receipt["operator_review_needed"],
                      "priced": receipt["fully_priced"], "unpriced": receipt["unpriced"],
                      "compared": receipt["fields_compared"],
                      "summary_fields": receipt["summary_fields_compared"],
                      "inventory_fields": receipt["inventory_fields_compared"],
                      "differences": 0}, sort_keys=True))
