"""Aggregate a minimized entry packet. Never import the market reader."""
from hashlib import sha256
import json
from pathlib import Path
from runpy import run_path


HERE = Path(__file__).resolve().parent
ENTRY = run_path(str(HERE / "entry.py"))
COMPARE = run_path(str(HERE / "barriers" / "mixed.py"))["compare"]


def summarize(raw):
    """Two independent calculations, no article IDs, off-roster labels or prices returned."""
    if not __debug__:
        raise RuntimeError("Use unoptimized Python for all comparison assertions.")
    report = ENTRY["check_entry"](raw)
    if not report["envelope_valid"]:
        return dict(research_only=True, orders=0, coverage="unavailable", selectable=[],
                    independent_agreement=None, reason="missing_or_unrecognized_packet")
    data = json.loads(raw)
    page = data["news_page"]
    peer = COMPARE(page["news"], seen=data["news_seen"], asof=data["quote_seen"], more=page["more"])
    assert sum(report["source_counts"].values()) == report["within_24h"]
    assert set(report["selectable"]) <= set(ENTRY["API"]["PRIMARY"])
    assert not report["partial"] or not report["selectable"]
    counts = report["mentions"]
    per_role = {role:sum(counts[s] for s in ENTRY["API"][role]) for role in ("PRIMARY","REVIEW")}
    assert sum(per_role.values()) == sum(counts.values())
    return report | dict(independent_agreement=True, packet_sha256=sha256(raw).hexdigest(),
                         news_seen=data["news_seen"], quote_seen=data["quote_seen"],
                         primary_mentions=per_role["PRIMARY"], review_mentions=per_role["REVIEW"],
                         publisher_labels_received=peer["sources"],
                         primary_unresolved=peer["unresolved"],
                         primary_without_observed_hit=peer["no_observed_hit"],
                         warnings=peer["warnings"], gaps=peer["reasons"])


def check():
    test = run_path(str(HERE / "lead.py"))
    packet, encode, row = (test[name] for name in ("packet","encoded","record"))
    # A provider clock passing at receipt may be too old or still ahead at quote.
    old = run_path(str(HERE / "first_entry.py"))
    a = row(900001, ["AAPL", "ILLUSTRATIVE", "SPY"])
    b = a | dict(symbols=["MSFT"])
    for clock in ("2026-12-30T17:37:32.877Z","2026-12-30T17:38:32.877Z"):
        base = packet([a]) | {"clock_utc":clock}
        assert old["check_entry"](encode(base | old["FIXED"]))["selectable"] == ["AAPL"]
        assert summarize(encode(base))["coverage"] == "unavailable"
    for items in ([a,a,b],[b,a,a],[a,b,a]):
        disputed = summarize(encode(packet(items)))
        assert disputed["coverage"] == "partial" and not disputed["selectable"]
        assert disputed["conflict_ids"] == 1 and disputed["exact_repeats"] == 1
        assert disputed["within_24h"] == 0 and disputed["independent_agreement"]
    positive = summarize(encode(packet([a])))
    assert positive["primary_mentions"] == positive["review_mentions"] == 1
    assert positive["selectable"] == ["AAPL"]
    for marker in (b"ILLUSTRATIVE", b"900001"):
        assert marker not in encode(positive)
    hits = [row(k, ["AMZN"]) for k in range(1,51)]
    full = summarize(encode(packet(hits)))
    assert full["within_24h"] == 50 and full["coverage"] == "partial" and not full["selectable"]
    assert not full["primary_without_observed_hit"] and len(full["primary_unresolved"]) == 17
    assert summarize(None)["coverage"]=="unavailable"
    return dict(synthetic_only=True, original_clock_gaps=2, corrected_clock_gaps=0,
                repeated_conflicts=3, at_limit_hits=50, at_limit_selectable=0)
