"""PIP-72. Offline source assertions and synthetic chronology, no app imports."""
from ast import Assign, Name, literal_eval, parse
from fractions import Fraction as F
from hashlib import sha256
from pathlib import Path
import json
import sys


ROOT = Path(__file__).resolve().parents[4]
APP = "outputs/crypto_consensus/"
FILES = (
    "agents/common.py", "agents/proof.py", "core/models.py", "dashboard/execution_notes.py",
    "data/feeds.py", "data/gmgn.py", "data/entry_quotes.py", "live/admission.py", "live/exchange.py",
    "live/orders.py", "live/session.py", "tests/test_entry_notice.py", "tests/test_exchange.py",
    "tests/test_feeds.py", "tests/test_session.py", "tests/test_orders.py",
)
OLD = "work/pip-market-coverage/live/exchange.py"
SPLIT = "work/pip-quote-notices/live/exchange.py"
VERIFIER = "work/pip-eight-evidence/verify_quote_notes.py"


def require(condition, tag):
    if not condition:
        raise ValueError(tag)


def static_evidence():
    source, hashes = {}, {}
    for name in [APP + file for file in FILES] + [OLD, SPLIT, VERIFIER]:
        path = ROOT / name
        require(path.resolve() == path and path.is_file(), "unexpected source path")
        data = path.read_bytes()
        hashes[name] = sha256(data).hexdigest()
        source[name] = data.decode("utf-8-sig").replace("\r\n", "\n")
    changes = {node.targets[0].id: literal_eval(node.value)
               for node in parse(source[VERIFIER]).body if isinstance(node, Assign)
               and isinstance(node.targets[0], Name) and node.targets[0].id in ("OLD", "SPLIT")}
    require(source[OLD].count(changes["OLD"]) == 1, "legacy predicate missing")
    require(source[OLD].replace(changes["OLD"], changes["SPLIT"]) == source[SPLIT],
            "notice branch has other exchange changes")
    lines = {}

    def sequence(name, *parts):
        code = source[APP + name]
        pos, anchors = 0, []
        for part in parts:
            pos = code.index(part, pos)
            anchors.append(code.count("\n", 0, pos) + 1)
            pos += len(part)
        lines[name] = anchors

    sequence("live/exchange.py", "async def check_order(", "started = time.time()",
             "fresh(order.observed_at, started, 90)", "asyncio.timeout(22)",
             "feeds.reprice([order.mint])", "fresh(quotes.quote_times.get(order.mint), time.time(), 30)",
             "validate_route_price(order,", changes["SPLIT"], "route.candidate_pools == {order.audited_pool}",
             "reverse = await route_for(", "prepared = await preflight(", "fresh(started, time.time(), 20)",
             "fresh(quotes.quote_times.get(order.mint), time.time(), 30)", "check_debit(", "return Checked(")
    sequence("data/feeds.py", "observed_at=at", "def _deepest_quotes(", "async def _fetch(",
             "asyncio.timeout(5)", 'response.headers.get("age", 0)', "if dated else now",
             "min(now - age, date)", "async def _quotes(", "pairs = _deepest_quotes(",
             "mints[i:i + 30]", "self._quotes(group)", "async def reprice(",
             "await self._quotes(tokens)", "quote_times={m: c.observed_at", "async def scan(",
             "c.observed_at - series[-1][0] >= 20")
    sequence("live/admission.py", "TTL = 30", "fresh(c.observed_at, now, 90)",
             "ages.extend(", "(c.quote_at, QUOTE_TTL)", "c.observed_at, audited_pool=c.pair")
    sequence("data/entry_quotes.py", "async def _leg(", "at = time.time()", "except _BridgeMismatch",
             "async def enrich_quotes(", "quote_at=at, exit_quote_at=back_at")
    sequence("live/session.py", "async def recheck(", "actual == order", "async def next_order(",
             "batch == self.last_scan", "self.last_scan = batch", "return await entry_for(",
             "checked = await check_order(", "await submit(")
    sequence("live/orders.py", "def verify_times(", "fresh(checked.started, now, 20)",
             "fresh(checked.reference_at, now, 30)", 'verify_times(ages, "at signing")',
             "journal.reserve(", 'verify_times(ages, "before broadcast")', "await _broadcast(")
    sequence("agents/common.py", "0 <= now - stamp <= limit")
    sequence("agents/proof.py", "QUOTE_TTL = 60", "MIGRATION_TTL = 90")
    sequence("core/models.py", "MAX_AGE = 120")
    return {"sha256": hashes, "ordered_source_anchors": lines,
            "prior_exchange_change_exactly_split_messages": True}


def stamp(received, age=None, date=None):
    """Valid parsed HTTP header numbers. Compute the age bound independently."""
    duration = 0 if age is None else age
    offset = 0 if date is None else received - date
    if duration < 0 or offset < -60 or max(duration, offset) > 120:
        return None
    return received - max(duration, offset)


def reason(vote, reference, now, *, pool=True, route_pool=True, band=True, depth=True):
    """Necessary comparisons only. No result can represent trading approval."""
    if reference is None or not 0 <= now - reference <= 30 or not depth:
        return "independent_data"
    if not band:
        return "price_band"
    if not pool:
        return "different_pool"
    if reference < vote:
        return "older"
    if not route_pool:
        return "route_pool"
    return "continue_checks"


def timing(vote, received, reference, tail, *, start=107, scan=105, proof=103):
    """Optimistic upper bound for a hypothetical replacement reading only."""
    require(vote <= proof <= scan <= start <= received and tail >= 0, "invalid synthetic chronology")
    if reason(vote, reference, received) != "continue_checks":
        return "blocked_at_reference"
    limits = {"order": start + 20, "independent": reference + 30,
              "vote_mark": vote + 90, "scan": scan + 30, "proof": proof + 60}
    tightest = min(limits, key=limits.get)
    return "time_only_possible" if received + tail <= limits[tightest] else tightest + "_expired"


def synthetic():
    vote = stamp(102, age=0, date=100)
    q = stamp(108, age=10, date=107)
    require((vote, q) == (100, 98) and stamp(108, 1, 98) == q, "headers")
    tests = [
        ("earlier", reason(vote, q, 108), "older"),
        ("restamp_shortcut", reason(vote, 108, 108), "continue_checks"),
        ("older_by_hundredth", reason(vote, F("99.99"), 108), "older"),
        ("equal", reason(vote, vote, 108), "continue_checks"),
        ("newer", reason(vote, 101, 108), "continue_checks"),
        ("exact_age_30", reason(vote, q, 128), "older"),
        ("expired", reason(vote, q, F("128.01"), pool=False), "independent_data"),
        ("future", reason(vote, 109, 108), "independent_data"),
        ("different_pool", reason(vote, q, 108, pool=False), "different_pool"),
        ("band_first", reason(vote, q, 108, pool=False, band=False), "price_band"),
        ("depth_first", reason(vote, q, 108, depth=False), "independent_data"),
        ("forward_pool_unresolved", reason(vote, q, 108, route_pool=False), "older"),
        ("forward_pool_later", reason(vote, vote, 108, route_pool=False), "route_pool"),
        ("fractional_vote", reason(F("100.25"), 100, 108), "older"),
        ("rounded_vote_shortcut", reason(int(F("100.25")), 100, 108), "continue_checks"),
        ("headers_absent", reason(vote, stamp(110), 110), "continue_checks"),
        ("no_date_age_present", reason(vote, stamp(110, 12), 110), "older"),
        ("no_age_date_present", reason(vote, stamp(110, None, 98), 110), "older"),
        ("retry_unchanged", timing(vote, 110, stamp(110, 12, 107), 2), "blocked_at_reference"),
        ("retry_advanced_but_short", timing(vote, 110, 99, 2), "blocked_at_reference"),
        ("retry_advanced", timing(vote, 110, 109, 2), "time_only_possible"),
        ("retry_too_late", timing(vote, 126, 125, 2), "order_expired"),
        ("postflight_overrun", timing(vote, 110, 109, 18), "order_expired"),
        ("boundary", timing(vote, 110, 109, 17), "time_only_possible"),
        ("scan_lifetime", timing(vote, 120, 119, 16, start=117), "scan_expired"),
        ("reference_lifetime", timing(82, 110, 82, 3), "independent_expired"),
    ]
    for label, got, expected in tests:
        require(got == expected, label)
    require(stamp(200, 121) is None and stamp(200, 120) == 80 and stamp(200, -1) is None
            and stamp(200, 0, 261) is None and stamp(200, 0, 260) == 200, "header bounds")
    replays = [stamp(t, t - 98, 107) for t in range(108, 129)]
    require(set(replays) == {98}, "stationary HTTP age bound")
    total = older = 0
    for t in range(108, 129):
        for age in range(0, 32):
            for date in range(97, 110):
                rq = stamp(t, age, date)
                for v in (F("99.99"), 100, F("100.25")):
                    total += 1
                    is_older = reason(v, rq, t) == "older"
                    expected = (max(age, t - date) <= 30 and (date < v or age > t - v))
                    require(is_older == expected, "timestamp characterization")
                    if is_older:
                        older += 1
                        require(0 <= t - v < 30, "vote age implication")
                        require(t + 20 < v + 60, "screening proof cannot bind if no earlier than mark")
    return {"initial": {"voted": vote, "received": 108, "http_date": 107,
                        "http_age": 10, "reference": q, "gap_seconds": vote - q},
            "named_checks": {label: result for label, result, _ in tests},
            "constant_snapshot_replays": len(replays), "grid_checks": total,
            "grid_earlier_and_fresh": older}


if __name__ == "__main__":
    require(sys.version_info[:2] == (3, 12), "Python 3.12 required")
    print(json.dumps({"scope": "static code plus synthetic timestamps only",
                      "static": static_evidence(), "synthetic": synthetic()},
                     indent=2, sort_keys=True))
