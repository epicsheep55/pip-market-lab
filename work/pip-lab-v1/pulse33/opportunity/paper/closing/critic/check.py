"""Independent quote-only replay of the fixed entry and exit seals."""
from collections import Counter
from decimal import Decimal
from functools import cmp_to_key
from hashlib import sha256
import json
from pathlib import Path
import re
from runpy import run_path

HERE = Path(__file__).resolve().parent
PAPER = HERE.parents[3] / "operator" / "paper"
SEALS = {
    "Entry": "eafc7dce88e505e5bc7503057a352386628a2a67bfddb410e6d5f6d6efee2379",
    "Exit": "a94c20ba2455fbcea1c0f61c93f4fa26ff6723cd0d98c7d2202abd0670ecb0ee",
}
NS = 10**9


def unique(fields):
    obj = dict(fields)
    if len(obj) != len(fields):
        raise ValueError("duplicate field")
    return obj


def packet(name):
    raw = (PAPER / (name + ".json")).read_bytes()
    assert sha256(raw).hexdigest() == SEALS[name]
    # The sealed layout puts each top-level key on its own indented line.
    out = {}
    for field in ("started", "clock_utc", "clock_seen", "quote_start", "quote_seen", "currency",
                  "feed", "in_window", "is_open", "symbols", "quote_page"):
        match, = re.finditer(rb'(?m)^  "' + field.encode("ascii") + rb'": ', raw)
        stop = re.search(rb',\r?\n  "|\r?\n\}', raw[match.end():])
        assert stop is not None
        fragment = raw[match.end():match.end() + stop.start()]
        out[field] = json.loads(fragment, parse_float=Decimal, object_pairs_hook=unique)
    return out


def frame(data, ref, minute):
    timestamp = ref["parse_tag"]
    start, provider, checked, request, seen = (timestamp(data[k]) for k in
        ("started", "clock_utc", "clock_seen", "quote_start", "quote_seen"))
    opening = timestamp(f"2026-12-30T17:{minute}:00Z")
    assert opening <= start <= provider <= checked <= request <= seen < opening + 120*NS
    assert data["is_open"] is True and 0 <= seen - provider <= 30*NS
    assert data["in_window"] is True and (data["feed"], data["currency"]) == ("iex", "USD")
    assert data["symbols"] == sorted(ref["MARKETS"])
    assert set(data["quote_page"]) == {"quotes"}
    quotes = data["quote_page"]["quotes"]
    assert type(quotes) is dict and set(quotes) == set(ref["MARKETS"])
    return seen, seen - provider, quotes


def run():
    source = HERE.parents[1] / "critic" / "evidence.py"
    assert sha256(source.read_bytes()).hexdigest() == "e66ce5816194865753f6f5a62fe52e358626612fb81bc024d2b20c3f97d0f285"
    ref = run_path(str(source))
    stamp = ref["parse_tag"]
    entry, exit_packet = packet("Entry"), packet("Exit")
    first, provider1, at_open = frame(entry, ref, 38)
    last, provider2, at_end = frame(exit_packet, ref, 53)
    assert last == stamp("2026-12-30T17:53:06.283775400Z")
    assert 780*NS <= last - first <= 1020*NS
    eligibility, spreads = {}, {}
    for symbol, q in at_end.items():
        status, accepted = ref["oracle"](symbol, q, last)
        if status == "recent IEX":
            # Scale both prices to the same denominator with exact integer products.
            a, u = q["ap"].as_integer_ratio()
            b, v = q["bp"].as_integer_ratio()
            num, den = 20000 * (a*v - b*u), a*v + b*u
            assert 0 < num and 0 < den
            if last - stamp(q["t"]) > 5*NS:
                status = "too old for paper"
            elif num > den * 25:
                status = "spread over 25 bps"
            else:
                status = "pass"
                spreads[symbol] = num, den
        assert accepted is (status == "pass")
        eligibility[symbol] = status

    def compare(a, b):
        n, d = spreads[a]
        m, c = spreads[b]
        return ((n*c > m*d) - (n*c < m*d)) or ((a > b) - (a < b))

    order = sorted(spreads, key=cmp_to_key(compare))
    counts = Counter(eligibility.values())
    assert order == ["NVDA", "AAPL", "GOOG", "AMZN", "GOOGL"]
    assert all(compare(s, t) < 0 for i, s in enumerate(order) for t in order[i+1:])
    assert counts == {"pass": 5, "old": 6, "too old for paper": 4,
                      "instrument under review": 3, "spread over 25 bps": 3}

    # AAPL was fixed before this check. The exit rank never selects the instrument.
    assert ref["oracle"]("AAPL", at_open["AAPL"], first) == ("recent IEX", True)
    assert eligibility["AAPL"] == "pass"
    t1, t2 = (stamp(rows["AAPL"]["t"]) for rows in (at_open, at_end))
    assert t1 <= first < t2 <= last
    assert (provider1, provider2) == (1_932_828_724, 1_369_098_621)
    assert (first - t1, last - t2) == (1_393_509_319, 1_383_941_128)
    assert (last - first, t2 - t1) == (896_165_506_100, 896_175_074_291)
    return {"sha256": SEALS["Exit"], "entry_sha256": SEALS["Entry"],
            "received": len(at_end), "eligible": len(order), "counts": dict(counts),
            "order": order, "eligibility": eligibility, "market_clock_age_ns": provider2,
            "receipt_gap_ns": last - first, "aapl_source_gap_ns": t2 - t1,
            "aapl_entry_age_ns": first - t1, "aapl_exit_age_ns": last - t2,
            "research_only": True, "orders": 0}


if __name__ == "__main__":
    print(json.dumps(run(), sort_keys=True))
