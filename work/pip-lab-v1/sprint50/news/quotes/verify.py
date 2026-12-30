"""Read only named public historical receipts and frozen control metadata. Output to stdout."""
from collections import Counter
from copy import deepcopy
from decimal import Decimal
from hashlib import sha256
from pathlib import Path
import json
import runpy
import sys

HERE = Path(__file__).resolve().parent
OP = HERE.parents[2] / "pulse33/operator"
FWD = OP / "paper/forward"
YEAR = OP / "yearend"
R = runpy.run_path(str(HERE / "reasons.py"))
FIXED = ("AAPL", "AMZN", "GOOGL", "NVDA")
ROSTER = "AAPL ABAT ALMU AMD AMST AMZN ESLT GOOG GOOGL LGHL MSFT NICE NVDA ONCY QNME RAVE SPY TEVA TSEM TULP VNQ".split()
SOURCES = {}
CHECKS = []


def read(path, expected):
    raw = path.read_bytes()
    digest = sha256(raw).hexdigest()
    assert digest == expected, path.name
    SOURCES[path.relative_to(OP).as_posix()] = digest
    return json.loads(raw, parse_float=Decimal)


def old_controls():
    refs = read(FWD / "Breakdown.json", "8399d16ca13dffaa10d2634073d3d502ee746c0f316f944fc5df312bc0ec83dc")["sources"]
    proof = read(FWD / "Proof.json", "ffa2854521fd096563eca624aad34972c8b8fa93ba34720c1132fadbf7a4a87a")
    assert proof["observed_slots"] == list(refs) == ["a1", "a2", "b1", "b2", "c2"]
    archive = {}
    counts = Counter()
    # An independent cross-product test on raw decimals. Do not use gap ratios or age from reasons.py.
    wide = set()
    age_first = set()
    core_bad = set()
    for key in refs:
        src = read(FWD / f"{key}.json", refs[key])
        rows = R["check_panel"](src, src["screen"])
        assert list(rows) == ROSTER
        for stored in src["screen"]["rows"]:
            s = stored["symbol"]
            status = stored["status"]
            counts[status] += 1
            if s in {"SPY", "TEVA", "VNQ"}:
                continue
            uid = (key, s)
            if status != "research price":
                core_bad.add(uid)
            if status in ("old", "over 5 seconds"):
                age_first.add(uid)
            raw = src["quote_page"]["quotes"][s]
            if 799 * raw["ap"] > 801 * raw["bp"]:
                wide.add(uid)
            assert (uid in wide) == ("over 25 bp" in rows[s]["blockers"])
        archive[key] = dict(seen=src["seen"], rows=rows)
    assert (len(core_bad), len(wide), len(age_first)) == (60, 59, 48)
    assert age_first <= wide < core_bad and core_bad - wide == {("b2", "AMZN")}
    assert counts["over 25 bp"] == 9 and counts["research price"] == 30
    # Original study used a different purchase amount. Reconcile presence of usable sides only.
    fixed = {}
    for interval in "abc":
        for s in FIXED:
            a = archive.get(interval + "1", {}).get("rows", {}).get(s)
            b = archive[interval + "2"]["rows"][s]
            status = ("no_entry" if not a or a["status"] != "research price" else
                      "open" if b["status"] != "research price" else "priced")
            fixed[f"{interval}/{s}"] = dict(opening=a["status"] if a else "missing reading",
                                             later=b["status"], original_status=status)
    assert Counter(r["original_status"] for r in fixed.values()) == proof["case_statuses"]["fixed"]
    return dict(first_decisions=dict(counts), in_scope_rejections=len(core_bad),
                wide_in_scope=len(wide), age_first_also_wide=len(age_first & wide),
                only_condition=["b2/AMZN"], original_fixed=fixed, panels=archive)


def fixture(slot):
    """Minimal projection of the published fictional control, with no collector or account data."""
    opening = slot == "opening"
    t = "2026-12-31T" + ("15" if opening else "20") + ":00:"
    seen = t + "11Z"
    market = t + "10Z"
    bid, ask = (99.99, 100) if opening else (100.50, 100.51)
    names = ["AAPL", "NVDA", "MSFT", "GOOG", "GOOGL", "AMZN"]
    quotes = {s: {"bp": bid, "ap": ask, "as": 50, "bs": 100, "c": ["R"], "ax": "V", "bx": "V",
                  "z": "C", "t": market} for s in names}
    src = dict(slot=slot, started=seen, checked=seen, provider=market, requested=seen, seen=seen, open=True,
               feed="iex", currency="USD", symbols=ROSTER.copy(), orders=0, research_only=True, quote_page=dict(quotes=quotes))
    rows = [dict(symbol=s, status="research price", ask=str(ask), bid=str(bid), age_ms=1000, source_utc=market)
            if s in names else dict(symbol=s, status="missing") for s in ROSTER]
    panel = dict(rows=rows, seen_utc=seen, market_clock_utc=market, open=True, feed="IEX", orders=0, research_only=True,
                 requested=21, received=6, trade_candidates=[], research_prices=6)
    selection = dict(news="AAPL", control="AMZN", reason="paired") if opening else None
    holdings = {s: dict(size=39, status="locked", available=50, ask="100") for s in FIXED} if opening else {}
    return src, dict(panel=panel, selection=selection, holdings=holdings)


def final(cap=100):
    present = cap is not None
    good = present and cap >= 39
    rows = {s: dict(size=39, ask="100", bid="100.5" if present else None,
                    bid_units=(cap if s == "AAPL" else 100) if present else None,
                    status="missing bid" if not present else "insufficient bid" if s == "AAPL" and not good else "priced")
            for s in FIXED}
    return dict(fixed=list(FIXED), overlap=["AAPL", "AMZN"], tagged="AAPL", control="AMZN", selection="paired",
                fixed_priced=4 if good else 3 if present else 0, results=rows, elapsed_ns=18000 * 10**9 if present else None,
                tagged_minus_control_pp={"0":"0", "5":"0", "20":"0"} if good else None)


def confirm(label, test):
    assert test, label
    CHECKS.append(label)


def refusal(label, operation):
    try:
        operation()
    except ValueError:
        CHECKS.append(label)
    else:
        raise AssertionError(label)


def tests():
    spec = read(YEAR / "Frozen.json", "be4ea6a826e3a8d9b835102221f8563d9a63b945a1ae41d84f9d521c4ab36d4a")
    pre = read(YEAR / "Preflight.json", spec["files"]["Preflight.json"])
    assert pre["fictional_only"] and pre["tests"] == 75
    assert {"short exit", "no double counting", "no fake sale", "unavailable later", "opening quantity cap"} <= set(pre["checks"])
    explain = R["explain"]
    a, first = fixture("opening")
    b, second = fixture("later")
    examples = {}
    before = deepcopy((a, first, b, second))
    opening = explain(a, first)
    confirm("opening unassessed", opening["coverage"]["fixed_priced"] is None and opening["coverage"]["unique_locked"] == 4)
    confirm("unassigned pass", [r["symbol"] for r in opening["quotes"]["opening"] if r["use"] == "unassigned"] == ["GOOG", "MSFT"])
    confirm("21 rows including omissions", opening["counts"]["opening"] == {"missing": 15, "research price": 6})
    for cap in (38, 39, 40):
        change = deepcopy(b)
        change["quote_page"]["quotes"]["AAPL"]["bs"] = cap
        result = explain(a, first, change, second, final(cap))
        cov = result["coverage"]
        apple = result["holdings"]["AAPL"]
        confirm(f"bid units {cap}", (cov["fixed_priced"], cov["pair_priced"], apple["shortage"], apple["surplus"]) ==
                {38: (3, False, 1, 0), 39: (4, True, 0, 0), 40: (4, True, 0, 1)}[cap])
        confirm(f"overlap {cap}", cov["unique_total"] == 4 and cov["overlap"] == ["AAPL", "AMZN"])
        examples[str(cap)] = dict(holding=apple, coverage=cov)
        if cap == 38:
            examples["trace"] = result
    lost = explain(a, first, outcome=final(None))
    confirm("missing panel", lost["coverage"]["fixed_unpriced"] == 4 and not lost["quotes"]["later"])
    examples["missing"] = lost["coverage"]
    absent = deepcopy(first)
    absent["selection"] = dict(news=None, control=None, reason="no new publications")
    none = explain(a, absent, b, second)
    confirm("fixed without pair", none["coverage"]["fixed_priced"] == 4 and none["coverage"]["pair_priced"] is None)
    for name in ("GOOG", "MSFT"):
        absent["holdings"][name] = deepcopy(absent["holdings"]["AAPL"])
    absent["selection"] = dict(news="GOOG", control="MSFT", reason="paired")
    six = explain(a, absent, b, second)["coverage"]
    confirm("no overlap", six["unique_priced"] == 6 and six["fixed_priced"] == 4 and six["pair_priced"])
    for n in (7, 0):
        raw, chk = deepcopy((a, first))
        quote = raw["quote_page"]["quotes"]["AAPL"]
        saved = chk["holdings"]["AAPL"]
        if n:
            quote["as"] = saved["available"] = saved["size"] = n
        else:
            quote.update(bp=4001, ap=4002)
            saved.update(ask="4002", size=0, status="under one share")
            chk["panel"]["rows"][0].update(bid="4001", ask="4002")
        result = explain(raw, chk, b, second)
        confirm(f"lock {n}", result["holdings"]["AAPL"]["size"] == n and result["coverage"]["fixed_priced"] == (4 if n else 3))
    for slot in ("opening", "later"):
        raw, checked, later, sc = deepcopy((a, first, b, second))
        source, panel = (raw, checked["panel"]) if slot == "opening" else (later, sc["panel"])
        source["quote_page"]["quotes"]["GOOGL"]["c"] = None
        panel["research_prices"] -= 1
        panel["rows"][ROSTER.index("GOOGL")] = dict(symbol="GOOGL", status="condition unverified")
        if slot == "opening":
            checked["holdings"]["GOOGL"] = dict(size=0, status="no price")
        res = explain(raw, checked, later, sc)
        confirm(f"invalid {slot} condition", res["holdings"]["GOOGL"]["status"] == ("no_entry" if slot == "opening" else "missing bid")
                and res["coverage"]["fixed_priced"] == 3 and res["coverage"]["pair_priced"])
    base = a["quote_page"]["quotes"]["AAPL"]
    for label, updates, expected in (
        ("exact five seconds", dict(t="2026-12-31T15:00:06Z"), "research price"),
        ("one ns old", dict(t="2026-12-31T15:00:05.999999999Z"), "over 5 seconds"),
        ("one ns ahead", dict(t="2026-12-31T15:00:11.000000001Z"), "future"),
        ("exact 25 bp", dict(ap=801, bp=799), "research price"),
        ("just over 25 bp", dict(ap=801.0000000001, bp=799), "over 25 bp"),
        ("just under 25 bp", dict(ap=800.9999999999, bp=799), "research price"),
        ("zero units", dict(bs=0), "price or depth"),
        ("boolean units", dict(bs=True), "price or depth"),
        ("wrong side", dict(ax="Q"), "venue"),
        ("wrong ticker", dict(symbol="AMD"), "identity"),
        ("wrong tape", dict(z="A"), "listing or tape"),
        ("crossed", dict(bp=101), "price or depth"),
        ("missing time", dict(t=None), "time")
    ):
        row = R["reason"]("AAPL", {"AAPL": dict(base, **updates)}, R["ns"](a["seen"]))
        confirm(label, row["status"] == expected)
    wrong = deepcopy(first)
    wrong["holdings"]["AAPL"]["size"] = 38
    refusal("premature resizing", lambda: explain(a, wrong, b, second))
    wrong = deepcopy(first)
    wrong["selection"]["news"] = "MSFT"
    refusal("replacement without holding", lambda: explain(a, wrong, b, second))
    wrong = deepcopy(second)
    wrong["panel"]["rows"][0]["status"] = "missing"
    refusal("changed decision", lambda: explain(a, first, b, wrong))
    wrong = deepcopy(b)
    wrong["quote_page"]["quotes"]["AAPL"]["bs"] = 38
    refusal("false coverage", lambda: explain(a, first, wrong, second, final()))
    refusal("one half of receipt", lambda: explain(a, first, b))
    refusal("late record as opening", lambda: explain(b, second))
    refusal("changed overlap", lambda: explain(a, first, b, second, dict(final(), overlap=[])))
    refusal("changed elapsed", lambda: explain(a, first, b, second, dict(final(), elapsed_ns=0)))
    confirm("inputs intact", (a, first, b, second) == before)
    return examples


if __name__ == "__main__":
    assert __debug__ and sys.version_info[:2] == (3, 12) and sys.flags.no_site and sys.flags.isolated and sys.dont_write_bytecode
    history = old_controls()
    fiction = tests()
    print(json.dumps(dict(reviewer="News worker 2", scope="offline quote decisions only", public_history=history,
                          fictional=fiction, fictional_tests=CHECKS, sources=SOURCES, observations_added=0, sales_added=0),
                     indent=2, sort_keys=True))
