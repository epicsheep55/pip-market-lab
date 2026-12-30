"""Offline synthetic reproduction. Never import the application or start readers.
Run without arguments to verify packaged results. --show prints a fresh run.
--export creates two evidence files once, refusing to replace existing files.
"""
import ast
from collections import Counter, defaultdict
from dataclasses import dataclass, replace
from decimal import Context, Decimal, localcontext
from hashlib import sha256
from itertools import permutations
import json
import math
from pathlib import Path
import re
import sys
from types import SimpleNamespace

from proposal import diff, propose

HERE = Path(__file__).resolve().parent
SOURCE = HERE.parents[1] / "pip-resilience"
T = 1_800_000_000
INPUTS = ("data/spot_public.py", "data/spot_teams.py", "agents/spot_panel.py",
          "core/spot_research.py", "data/feeds.py")


def pure(files):
    """Build separate namespaces from specified source declarations only."""
    def select(name, names, **extra):
        space = dict(__name__=__name__, dataclass=dataclass, Decimal=Decimal, Context=Context,
                     localcontext=localcontext, re=re, math=math, Counter=Counter,
                     defaultdict=defaultdict, **extra)
        tree = ast.parse(files[name])
        picked = []
        want = set(names.split())
        for node in tree.body:
            if isinstance(node, ast.Assign):
                labels = {n.id for n in ast.walk(node.targets[0]) if isinstance(n, ast.Name)}
                if labels & want:
                    picked.append(node)
                    want -= labels
            if isinstance(node, (ast.ClassDef, ast.FunctionDef)):
                if node.name == "PublicSpot" and "_observations" in want:
                    picked.append(next(n for n in node.body if getattr(n, "name", "") == "_observations"))
                    want.remove("_observations")
                if node.name in want:
                    picked.append(node)
                    want.remove(node.name)
        if want:
            raise ValueError(f"Missing declarations in {name}: {sorted(want)}")
        unit = ast.Module(picked, type_ignores=[])
        if any(isinstance(n, (ast.Import, ast.ImportFrom)) for n in ast.walk(unit)):
            raise ValueError("Unexpected import")
        exec(compile(unit, name, "exec", dont_inherit=True), space)
        return SimpleNamespace(**space)

    reader = select(INPUTS[0], "_DECIMAL Spot _Market _number _minimum _spot _observations")
    teams = select(INPUTS[1], "TEAM_IDS TITLES MANDATES _SYMBOLS _TEAM_BY_BASE team_for")
    panel = select(INPUTS[2], "_Rules _RULES VETOES AGENTS MAX_AGE MAX_GAP _WINDOWS _number "
                   "_problem _changes observed_moves _vote _reading _market _liquidity _tally evaluate")
    research = select(INPUTS[3], "EXPIRY TRACK_ONLY CENTRAL PASS LEGS DAY MARK_DEADLINE MARK_COST "
                      "REFERENCE_SIZE finite _sane _mark_quote _checked score Cue Team Research",
                      AGENTS=panel.AGENTS, evaluate=panel.evaluate, observed_moves=panel.observed_moves,
                      TEAM_IDS=teams.TEAM_IDS, TITLES=teams.TITLES, MANDATES=teams.MANDATES,
                      team_for=teams.team_for)
    clock = SimpleNamespace(time=lambda: T + 60)
    feeds = select(INPUTS[4], "PEG_MIN PEG_MAX _num _count _binance_rows _chart _trend", time=clock)
    return SimpleNamespace(reader=reader, teams=teams, panel=panel, research=research, feeds=feeds)


def tick(symbol="BTCUSDT", stamp=T, **changes):
    row = dict(symbol=symbol, closeTime=stamp * 1000, lastPrice="100.01", highPrice="102",
               lowPrice="96", weightedAvgPrice="99", bidPrice="100", askPrice="100.02",
               bidQty="60", askQty="60", quoteVolume="30000000", count=60000,
               priceChangePercent="1")
    row.update(changes)
    return row


def fixture():
    return SimpleNamespace(_conflicts={}, _markets={s + "USDT": (s, "USDT", 5.0)
                                                     for s in ("BTC", "ADA", "UNI", "XYZ")})


def read(lib, rows, now, reader=None):
    return lib.reader._observations(reader or fixture(), rows, now)


def team(doc, key="majors"):
    return next(t for t in doc["teams"] if t["key"] == key)


def mark(lib, rows):
    engine = lib.research.Research()
    engine.teams["networks"].cues.append(lib.research.Cue("ADAUSDT", T, 100, 10))
    now = T + 921
    result = engine.review(read(lib, [*rows, tick(stamp=now)], now), now)
    assert result["trading"] is False and result["research"] is True
    event = team(result, "networks")["marks"]["recent"][0]
    return round(event["change"], 6) if event["change"] is not None else event["state"]


def duplicate_cases(lib):
    def ada(offset, bid):
        return tick("ADAUSDT", T + offset, bidPrice=str(bid), askPrice="102")
    a, b, old, new = ada(920, 101), ada(920, 99), ada(919, 98), ada(921, 100.5)
    return {key: [mark(lib, order) for order in permutations(group)]
            for key, group in (("reversed", (a, b)), ("older", (a, b, old)),
                               ("duplicate", (a, b, a)), ("newer", (a, b, new)),
                               ("identical", (a, a)))}


def replay_cases(lib):
    engine = lib.research.Research()
    s, guard = read(lib, [tick(bidQty="5"), tick("XYZUSDT")], T)
    for i in range(14, 0, -1):
        shift = i * .05
        when = T - i * 65
        engine.review([replace(s, price=s.price-shift, bid=s.bid-shift, ask=s.ask-shift,
                               at=when, bid_usd=6000)], when)
    original = team(engine.review([s], T + 1))["rows"][0]
    changed = team(engine.review([replace(s, bid_usd=6000), guard], T + 66))
    assert original["yes"] == 10 and original["vetoes"] == ["LIQUIDITY_DATA"]
    fields = {"bid_usd": 6000, "ask_usd": 50, "pct24": -5, "volume": 10, "trades": 1,
              "high": 104, "low": 95, "vwap": 98, "minimum": 10, "price": 100.0,
              "bid": 99.99, "ask": 100.04, "at": T - 1, "unchanged": None, "newer": None}
    accepted = []
    for field, value in fields.items():
        e = lib.research.Research()
        e.review([s], T + 1)
        if field == "unchanged":
            revised = s
        elif field == "newer":
            revised = replace(s, at=T+65, bid_usd=6000)
        else:
            revised = replace(s, **{field: value})
        if team(e.review([revised, guard], T + 66))["count"]:
            accepted.append(field)
    return {"before_yes": original["yes"], "before_vetoes": original["vetoes"],
            "revised_yes": changed["rows"][0]["yes"] if changed["rows"] else None,
            "new_flags": changed["marks"]["flags"], "accepted_edits_or_controls": accepted}


def conflict_memory(lib):
    a = tick("ADAUSDT", T + 910, bidPrice="101", askPrice="102")
    b = dict(a, bidPrice="99")
    out = {}
    for key, row in (("A", a), ("B", b), ("older", dict(a, closeTime=(T+909)*1000)),
                     ("newer", dict(a, closeTime=(T+974)*1000))):
        reader = fixture()
        now = T + 910
        first = read(lib, [a, b, tick(stamp=now)], now, reader)
        now += 65
        second = read(lib, [row, tick(stamp=now)], now, reader)
        out[key] = ["ADA" in {q.base for q in packet} for packet in (first, second)]
    reader = fixture()
    try:
        read(lib, [a, b], T+910, reader)
        out["ambiguous_only"] = "accepted"
    except ValueError:
        out["ambiguous_only"] = "rejected"
    # Accepted A, conflicting B (entire poll rejected), then original A again.
    e = lib.research.Research()
    s, guard = read(lib, [tick(), tick("XYZUSDT")], T)
    e.review([s], T)
    try:
        e.review([replace(s, bid=99.99)], T+30)
    except ValueError as exc:
        assert str(exc) == "No fresh markets"
    else:
        raise AssertionError("an inconsistent bid cannot pass")
    out["A_B_A_recaptured"] = bool(team(e.review([s, guard], T+60))["count"])
    out["A_B_newer"] = bool(team(e.review([replace(s, at=T+1)], T+90))["count"])
    for key, second in (("conflicting", replace(s, bid_usd=900)), ("identical", s)):
        e = lib.research.Research()
        assert not team(e.review([s, second, guard], T))["count"]
        out["direct_" + key + "_recaptured"] = bool(team(e.review([s, guard], T+65))["count"])
    # Contrast a duplicated revision B,B with an exact replay A,A after accepting A.
    for key, second in (("BB", replace(s, bid_usd=900)), ("AA", s)):
        e = lib.research.Research()
        e.review([s], T)
        assert not team(e.review([second, second, guard], T+30))["count"]
        out["A_" + key + "_A_recaptured"] = bool(team(e.review([s, guard], T+60))["count"])
        assert team(e.review([replace(s, at=T+1)], T+90))["count"] == 1
    # Ambiguity remains binding at 120 seconds, then its entries expire.
    reader = fixture()
    read(lib, [a, b, tick(stamp=T+910)], T+910, reader)
    remaining = read(lib, [a, tick(stamp=T+1030)], T+1030, reader)
    out["age_120_recaptured"] = "ADA" in {s.base for s in remaining}
    read(lib, [tick(stamp=T+1031)], T+1031, reader)
    assert not reader._conflicts
    out["latest_valid_age"] = T - read(lib, [tick(stamp=T-1), tick(askQty=0)], T)[0].at
    return out


def depth(lib, qty="1200000"):
    uni, btc = read(lib, [tick("UNIUSDT", lastPrice="0.00015005", highPrice="0.000153",
        lowPrice="0.000144", weightedAvgPrice="0.000148", bidPrice="0.00015", bidQty=qty,
        askPrice="0.00015010", askQty="7000000", quoteVolume="5000000", count=20000,
        priceChangePercent="2"), tick()], T)
    history = [(T-i*100, uni.price-i*0.0000002) for i in range(9, 0, -1)]
    p = lib.panel.evaluate(uni, lib.teams.team_for(uni.base), btc, history, T)
    return {"bid_value": uni.bid_usd, "yes": p["yes"], "vetoes": p["vetoes"],
            "research_flag": lib.research._checked(p)}


def floor_guards(lib):
    samples = [("0.00010031", "1794437.24454192"), ("0.00010092", "1783590.96313912"),
               ("0.00015", "1199999." + "9"*32), ("0.00018", "999999." + "9"*32)]
    results = []
    with localcontext(Context(prec=128)):
        for price, qty in samples:
            exact = Decimal(price) * Decimal(qty)
            assert exact < 180
            s = read(lib, [tick(bidPrice=price, bidQty=qty)], T)[0]
            results.append(dict(exact=str(exact), stored=s.bid_usd, at_least_180=s.bid_usd >= 180))
        # Use the actual parser, on both sides of every team's exact integer floor.
        tested = mismatches = 0
        for rule in lib.panel._RULES.values():
            for limit in (rule.side, rule.side // 5):
                assert rule.side % 5 == 0
                for step in (-1000, -100, -10, -1, 0, 1, 10, 100, 1000):
                    value = Decimal(limit) + Decimal(step).scaleb(-16)
                    row = tick(bidPrice="1", askPrice="2", bidQty=str(value), askQty=str(value/2))
                    s = read(lib, [row], T)[0]
                    for amount in (s.bid_usd, s.ask_usd):
                        mismatches += int((amount >= limit) != (value >= limit))
                        tested += 1
    return {"cases": results, "thresholds_tested": tested, "mismatches": mismatches}


def turnover(lib):
    seen = {}
    for value in ("4999999.9999999999", "5000000", "5000000.0000000001"):
        q = read(lib, [tick(quoteVolume=value)], T)[0]
        p = lib.panel.evaluate(q, "majors", q, [], T)
        seen[value] = {"parsed": q.volume, "liquidity": "LIQUIDITY_DATA" not in p["vetoes"]}
    mismatches = tested = 0
    with localcontext(Context(prec=128)):
        for rule in lib.panel._RULES.values():
            for limit in (rule.turnover, rule.turnover // 5):
                assert rule.turnover % 5 == 0
                for step in (-1000,-100,-10,-1,0,1,10,100,1000):
                    value = Decimal(limit) + Decimal(step).scaleb(-10)
                    actual = read(lib, [tick(quoteVolume=str(value))], T)[0].volume
                    mismatches += int((actual >= limit) != (value >= limit))
                    tested += 1
    return dict(examples=seen, thresholds_tested=tested, mismatches=mismatches)


def bad_panel(lib):
    universe = lib.research.Team.review.__globals__
    previous = universe["evaluate"]
    def broken(*args):
        result = previous(*args)
        del result["blocked"]
        return result
    try:
        universe["evaluate"] = broken
        doc = lib.research.Research().review(read(lib, [tick(bidQty="5"), tick("XYZUSDT")], T), T)
        return {k: team(doc)[k] for k in ("count", "faults", "blockers")}
    finally:
        universe["evaluate"] = previous


def tiny_input(lib):
    s, guard = read(lib, [tick(), tick("XYZUSDT")], T)
    e = lib.research.Research()
    e.review([replace(s, price=1e-310), guard], T)
    doc = e.review([replace(s, at=T+65)], T+65)
    try:
        json.dumps(doc, allow_nan=False)
        return True
    except ValueError:
        return False


def bars(end=T, close=100, zero=None, mode="both"):
    rows = []
    for i in range(288, -1, -1):
        s = end - 300 * i
        value = close if i == 0 else 100
        volume = int(s != zero or mode == "count")
        count = int(s != zero or mode == "volume")
        rows.append([s*1000, 100, max(value, 100), min(value, 100), value, volume,
                     s*1000+299999, 100, count, 0, 0, 0])
    return rows


def accepted(lib, rows, at=T+60):
    original = lib.feeds.time.time
    try:
        lib.feeds.time.time = lambda: max(T+60, at)
        lib.feeds._trend(rows, "Binance", "SOL", at)
        return True
    except ValueError as exc:
        if str(exc) not in {"no recent trading", "future kline", "stale market", "incomplete 5m candles"}:
            raise
        return False
    finally:
        lib.feeds.time.time = original


def candle_cases(lib):
    details = {}
    for key, end, zero, mode in (("active", T, T-300, "both"),
                                ("closed_only", T-300, T-300, "both"),
                                ("zero_previous", T-300, T-600, "both"),
                                ("zero_trades", T, T-300, "count"),
                                ("zero_volume", T, T-300, "volume"),
                                ("active_empty", T, T, "both"),
                                ("all_good", T, None, "both")):
        rows = bars(end, zero=zero, mode=mode)
        details[key] = sum(accepted(lib, [*rows[:-3], *last]) for last in permutations(rows[-3:]))
    return details


def clock_guards(lib):
    valid = bars()
    out = {str(offset): accepted(lib, valid, T+offset) for offset in (-11,-10,-1,0,1,299,300)}
    out["dead_previous_future"] = accepted(lib, bars(zero=T-300), T-10)
    out["current_at_close_zero"] = accepted(lib, bars(zero=T), T+300)
    out["duplicate"] = accepted(lib, valid[:-1]+[valid[-2]])
    return out


def threshold(lib):
    result = {}
    for close in (89.9999, 90, 90.0001, 94, 100):
        change, span, _ = lib.feeds._trend(bars(close=close), "Binance", "SOL", T+60)
        result[str(close)] = dict(change=change, span=span, above_negative_ten=change > -10)
    return result


def controls(lib):
    # Test every binary 10-of-12 ballot and each WAIT independently of price inputs.
    votes = [lib.panel._vote(a, True, "control", 100) for a in lib.panel.AGENTS]
    total = 0
    assert lib.panel.AGENTS[:2] == ("MARKET_RISK", "LIQUIDITY_DATA")
    for mask in range(1 << 12):
        varied = [dict(v, vote="YES" if mask & (1 << i) else "NO") for i, v in enumerate(votes)]
        p = lib.panel._tally(varied, 0)
        assert lib.research._checked(p) == (mask.bit_count() >= 10 and mask & 3 == 3)
        total += 1
    for i in range(12):
        varied = [dict(v, vote="WAIT" if j == i else "YES") for j, v in enumerate(votes)]
        assert not lib.research._checked(lib.panel._tally(varied, 0))
        total += 1
    for bad in (tick(bidPrice="100.02"), tick(bidPrice="101"), tick(bidQty="NaN"),
                tick(bidQty=1e-310), tick(stamp=T+1), tick(stamp=T-121)):
        good = read(lib, [bad, tick("XYZUSDT")], T)
        assert [s.base for s in good] == ["XYZ"]
    assert len(read(lib, [tick(stamp=T-120)], T)) == 1
    return total


def run(lib):
    return dict(orders=duplicate_cases(lib), memory=conflict_memory(lib), replay=replay_cases(lib),
                depth={q: depth(lib, q) for q in ("1199999", "1200000", "1200001")},
                precision=floor_guards(lib), turnover=turnover(lib), clock=clock_guards(lib),
                candles_accepted_out_of_six=candle_cases(lib), trend=threshold(lib),
                malformed=bad_panel(lib), direct_input_json=tiny_input(lib),
                tally_controls=controls(lib))


def verify(old, new):
    assert old["orders"]["reversed"] == [0.798, -1.198]
    for key in ("reversed", "older", "duplicate"):
        assert set(new["orders"][key]) == {"waiting"}
    for case in (old, new):
        assert set(case["orders"]["newer"]) == {0.299}
        assert set(case["orders"]["identical"]) == {0.798}
        assert not case["depth"]["1199999"]["research_flag"]
        assert case["depth"]["1200001"]["research_flag"]
        assert not case["trend"]["89.9999"]["above_negative_ten"]
        assert case["trend"]["90.0001"]["above_negative_ten"]
        assert case["memory"]["latest_valid_age"] == 1
        assert case["memory"]["A_B_newer"]
    assert old["replay"]["new_flags"] == 1 and new["replay"]["new_flags"] == 0
    assert new["replay"]["accepted_edits_or_controls"] == ["unchanged", "newer"]
    assert old["memory"]["A_B_A_recaptured"] and not new["memory"]["A_B_A_recaptured"]
    for key in ("A", "B", "older"):
        assert new["memory"][key] == [False, False]
    assert new["memory"]["newer"] == [False, True]
    assert new["memory"]["ambiguous_only"] == "rejected"
    assert not new["memory"]["age_120_recaptured"]
    assert not new["memory"]["direct_conflicting_recaptured"]
    assert new["memory"]["direct_identical_recaptured"]
    assert old["memory"]["A_BB_A_recaptured"] and not new["memory"]["A_BB_A_recaptured"]
    assert new["memory"]["A_AA_A_recaptured"]
    assert old["depth"]["1200000"]["vetoes"] == ["LIQUIDITY_DATA"]
    assert new["depth"]["1200000"] == dict(bid_value=180., yes=11, vetoes=[], research_flag=True)
    assert not any(row["at_least_180"] for row in new["precision"]["cases"])
    assert new["precision"]["mismatches"] == 0
    assert new["turnover"]["mismatches"] == 0
    assert old["turnover"]["examples"]["4999999.9999999999"]["liquidity"]
    assert [v["liquidity"] for v in new["turnover"]["examples"].values()] == [False, True, True]
    assert old["candles_accepted_out_of_six"]["active"] == 4
    assert new["candles_accepted_out_of_six"] == dict(active=0, closed_only=0,
        zero_previous=6, zero_trades=0, zero_volume=0, active_empty=6, all_good=6)
    assert old["clock"]["-10"] and not new["clock"]["-10"]
    assert all(new["clock"][key] == (key in {"0","1","299","300"}) for key in new["clock"])
    assert old["trend"]["90"]["above_negative_ten"] and new["trend"]["90"]["change"] == -10
    assert old["malformed"]["blockers"] and new["malformed"] == dict(count=0, faults=1, blockers=[])
    assert not old["direct_input_json"] and new["direct_input_json"]


def main():
    if not __debug__:
        raise RuntimeError("Run without optimization so assertions execute")
    raw = {name: (SOURCE / name).read_text(encoding="utf-8-sig") for name in INPUTS}
    candidate = propose(raw)
    for name in INPUTS:
        compile(candidate[name], name, "exec")
    old, new = run(pure(raw)), run(pure(candidate))
    verify(old, new)
    evidence = dict(verified=True, scope="synthetic, source declarations only, research only",
                    source_sha256_utf8_lf={k: sha256(v.encode()).hexdigest() for k, v in raw.items()},
                    original=old, candidate=new)
    payloads = {"candidate.diff": diff(raw, candidate),
                "evidence.json": json.dumps(evidence, indent=2, allow_nan=False) + "\n"}
    if sys.argv[1:] == ["--show"]:
        print(payloads["evidence.json"])
        return
    if sys.argv[1:] == ["--export"]:
        for name, text in payloads.items():
            with (HERE / name).open("x", encoding="utf-8", newline="\n") as f:
                f.write(text)
    elif sys.argv[1:]:
        raise ValueError("Use --show, --export, or no arguments")
    for name, text in payloads.items():
        if (HERE / name).read_text(encoding="utf-8") != text:
            raise ValueError(f"Results changed: {name}")
    print("Verified isolated before/after evidence, 4,108 tally controls per version, and candidate.diff")


if __name__ == "__main__":
    main()
