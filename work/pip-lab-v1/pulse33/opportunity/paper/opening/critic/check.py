"""Read just the authorized opening quote fields after verifying the whole-file seal."""
from collections import Counter
from decimal import Decimal
from functools import cmp_to_key
from hashlib import sha256
import json
from pathlib import Path
import re
from runpy import run_path

HERE = Path(__file__).resolve().parent
ENTRY = HERE.parents[3] / "operator" / "paper" / "Entry.json"
ORACLE = HERE.parents[1] / "critic" / "evidence.py"
SHA = "eafc7dce88e505e5bc7503057a352386628a2a67bfddb410e6d5f6d6efee2379"


def unique(items):
    out = dict(items)
    if len(out) != len(items):
        raise ValueError("duplicate quote field")
    return out


def finite(_):
    raise ValueError("invalid decimal")


def packet():
    raw = ENTRY.read_bytes()
    assert sha256(raw).hexdigest() == SHA
    # This hash fixes the pretty-printed form. Decode only the requested values.
    selected = {}
    for key in ("clock_seen", "clock_utc", "currency", "feed", "in_window", "is_open",
                "quote_page", "quote_seen", "quote_start", "started", "symbols"):
        prefix = b'  "' + key.encode("ascii") + b'": '
        start, = re.finditer(b"(?m)^" + re.escape(prefix), raw)
        stop = re.search(rb',\r?\n  "|\r?\n\}', raw[start.end():])
        assert stop is not None
        piece = raw[start.end():start.end() + stop.start()]
        selected[key] = json.loads(piece, object_pairs_hook=unique, parse_float=Decimal,
                                   parse_constant=finite)
    return selected


def ratio(q):
    # Common currency scale cancels. No division, rounded spread or decimal context.
    a, b = q["ap"].as_integer_ratio()
    c, d = q["bp"].as_integer_ratio()
    return 20000 * (a*d - c*b), a*d + c*b


def run():
    entry = packet()
    assert sha256(ORACLE.read_bytes()).hexdigest() == "e66ce5816194865753f6f5a62fe52e358626612fb81bc024d2b20c3f97d0f285"
    ref = run_path(str(ORACLE))
    stamp = ref["parse_tag"]
    roster = sorted(ref["MARKETS"])
    assert entry["symbols"] == roster
    assert entry["currency"] == "USD" and entry["feed"] == "iex"
    assert entry["is_open"] is True and entry["in_window"] is True
    start, clock, checked, request, seen = (stamp(entry[k]) for k in (
        "started", "clock_utc", "clock_seen", "quote_start", "quote_seen"))
    assert stamp("2026-12-30T17:38:00Z") <= start <= clock <= checked <= request <= seen
    assert seen < stamp("2026-12-30T17:40:00Z")
    assert 0 <= seen - clock <= 30_000_000_000
    assert set(entry["quote_page"]) == {"quotes"}
    quotes = entry["quote_page"]["quotes"]
    assert type(quotes) is dict and set(quotes) <= set(roster)
    eligibility, margins = {}, {}
    for symbol in roster:
        if symbol not in quotes:
            eligibility[symbol] = "missing"
            continue
        q = quotes[symbol]
        status, eligible = ref["oracle"](symbol, q, seen)
        if status == "recent IEX":
            age = seen - stamp(q["t"])
            n, d = ratio(q)
            assert age >= 0 and n > 0 and d > 0
            if age > 5_000_000_000:
                status = "too old for paper"
            elif n > 25*d:
                status = "spread over 25 bps"
            else:
                status = "pass"
                margins[symbol] = (n, d)
        assert (status == "pass") is eligible
        eligibility[symbol] = status

    def compare(x, y):
        a, b = margins[x]
        c, d = margins[y]
        return ((a*d > b*c) - (a*d < b*c)) or ((x > y) - (x < y))

    order = sorted(margins, key=cmp_to_key(compare))
    assert order == ["AAPL", "NVDA", "AMZN", "GOOGL", "MSFT"]
    assert all(compare(a, b) < 0 for i, a in enumerate(order) for b in order[i+1:])
    counts = Counter(eligibility.values())
    assert counts == {"pass": 5, "old": 7, "too old for paper": 4,
                      "spread over 25 bps": 2, "instrument under review": 3}
    assert seen - clock == 1_932_828_724
    return {"sha256": SHA, "received": len(quotes), "eligible": len(order),
            "order": order, "eligibility": eligibility, "counts": dict(counts),
            "market_clock_age_ns": seen - clock, "research_only": True, "orders": 0}


if __name__ == "__main__":
    print(json.dumps(run(), sort_keys=True))
