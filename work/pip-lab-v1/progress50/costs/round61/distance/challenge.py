"""Black-box controls on fictitious bars and lots. No archive reads."""
from copy import deepcopy
from datetime import datetime, timedelta
from decimal import Decimal as D


def _hour(offset):
    return (datetime(2025, 8, 1) + timedelta(hours=offset)).strftime("%Y-%m-%dT%H:00Z")


def _fixture(kind):
    # All numbers below are invented decimal strings. The sole unit enters at
    # 0.50000, pays 0.50050 after adjustment and risks a stop at 0.425425.
    terms = dict(minimum="0.1", maximum="3", step="0.1", tick="0.00001",
                 min_funds="0.1", quote_min="0.1", quote_max="10", quote_step="0.01")
    rules = {"BTC": {k: D(v) for k, v in terms.items()}}
    bars = {}
    for h in range(1, 8):
        bars["kucoin", "BTC", _hour(h)] = dict(open="0.50", low="0.48", close="0.51")
    bars["kucoin", "BTC", _hour(7)]["close"] = "0.60"
    if kind == "time":
        last, reason = 79, "time"
        for h in range(8, last):
            bars["kucoin", "BTC", _hour(h)] = dict(open="0.50", low="0.48", close="0.51")
        # The sale is already known before the deep low and close.
        bars["kucoin", "BTC", _hour(last)] = dict(open="0.53", low="0.01", close="0.02")
        sell, gross, credit, settled = "0.52947", "0.03", "0.52874053", "8.02754003"
    elif kind == "gap":
        last, reason = 8, "stop"
        bars["kucoin", "BTC", _hour(last)] = dict(open="0.40", low="0.39", close="5.00")
        sell, gross, credit, settled = "0.39960", "-0.10", "0.3990004", "7.8977999"
    else:
        last, reason = (7 if kind == "instant" else 9), "stop"
        if last == 9:
            bars["kucoin", "BTC", _hour(8)] = dict(open="0.50", low="0.425426", close="0.51")
        bars["kucoin", "BTC", _hour(last)] = dict(open="0.50", low="0.425425", close="8.00")
        sell, gross, credit, settled = "0.42499", "-0.074575", "0.42436501", "7.92316451"
    bars["kucoin", "BTC", _hour(last + 1)] = dict(open="0.60", low="0.50", close="7.00")
    sale = dict(window="full", feed="kucoin", micro=200, decision=_hour(6), symbol="BTC",
                entry=_hour(7), exit=_hour(last), reason=reason, units=D(1), buy=D("0.5005"),
                sell=D(sell), debit=D("0.5012005"), credit=D(credit),
                net=D(settled)-8, gross=D(gross), settled=D(settled), cap=D("0.62"))
    return [sale], bars, rules, _hour(0)


def _events(out, marks, sold):
    events = out["events"]
    assert out["marks"] == marks, "mark count"
    assert [e["kind"] for e in events] == ["start"] + ["mark"] * marks + ["sale"] * sold
    assert events[0]["at"] == _hour(0) and events[0]["equity"] == D(8)
    for j in range(marks):
        e = events[j+1]
        assert (e["hour"], e["at"]) == (_hour(7+j), _hour(8+j)), "mark clock"
        assert (e["symbol"], e["decision"], e["base"]) == ("BTC", _hour(6), D(8))
        assert e["equity"] == (D("8.0974001") if j == 0 else D("8.00758001")), "paper cash"


def _complete(walk, kind, marks, confirmed, omit_unused):
    args = _fixture(kind)
    sales, bars, _, _ = args
    sale = sales[0]
    if omit_unused:
        source = bars["kucoin", "BTC", sale["exit"]]
        del source["close"]
        if kind == "time":
            del source["low"]
    original = deepcopy(args)
    out = walk(*args)
    assert args == original, "input mutation"
    assert out["missing"] == out["invalid"] == out["unresolved"] == 0 and not out["problem"]
    assert out["outstanding_debit"] == 0 and out["remaining_cash"] == sale["settled"]
    _events(out, marks, 1)
    exit_event = out["events"][-1]
    assert (exit_event["hour"], exit_event["at"]) == (sale["exit"], _hour(confirmed))
    assert exit_event["equity"] == exit_event["base"] == sale["settled"], "cash at exit"
    assert exit_event["symbol"] == "BTC" and exit_event["decision"] == _hour(6)


def _broken(walk, kind, h, cause, classification):
    args = _fixture(kind)
    sales, bars, rules, _ = args
    key = ("kucoin", "BTC", _hour(h))
    bar = bars[key]
    if cause == "wrong source":
        bars["binance", "BTC", _hour(h)] = bars.pop(key)
    elif cause == "missing bar":
        del bars[key]
    elif cause == "missing close":
        del bar["close"]
    elif cause == "null close":
        bar["close"] = None
    elif cause == "missing exit open":
        del bar["open"]
    elif cause == "missing stop low":
        del bar["low"]
    elif cause == "broken close":
        bar["close"] = "not-a-price"
    elif cause == "zero opening":
        bar["open"] = "0"
    elif cause == "nonfinite close":
        bar["close"] = "NaN"
    elif cause == "low above close":
        bar["close"] = "0.47"
    elif cause == "close below actual low":
        bar["close"] = "0.425425"
    elif cause == "first touch earlier":
        bar["low"] = "0.425425"
    elif cause == "untriggered stop":
        bar["low"] = "0.426"
    elif cause == "illegal mark notional":
        rules["BTC"]["quote_max"] = D("0.55")
    elif cause == "wrong entry price":
        bar["open"] = "0.501"
    elif cause == "wrong sale gross":
        sales[0]["gross"] += D("0.000001")
    elif cause == "earliest fault":
        del bar["close"]
        bars["kucoin", "BTC", _hour(h+1)]["close"] = "bad"
    else:
        raise AssertionError("unknown synthetic mutation")
    out = walk(*args)
    assert (out["missing"], out["invalid"]) == (int(classification == "missing"),
                                               int(classification == "invalid")), "type of hold"
    assert out["unresolved"] == 1 and _hour(h) in out["problem"], "first fault"
    assert out["outstanding_debit"] == D("0.5012005") and out["remaining_cash"] == D("7.4987995")
    _events(out, h-7, 0)


def _prior_sale(walk):
    sales, bars, rules, start = _fixture("gap")
    more, new_bars, _, _ = _fixture("touch")
    later = dict(more[0], decision=_hour(18), entry=_hour(19), exit=_hour(21),
                 settled=D("7.82096441"))
    sales.append(later)
    for h in (7, 8, 9):
        bars["kucoin", "BTC", _hour(h+12)] = new_bars["kucoin", "BTC", _hour(h)]
    del bars["kucoin", "BTC", _hour(20)]["close"]
    result = walk(sales, bars, rules, start)
    assert result["missing"] == result["unresolved"] == 1 and result["invalid"] == 0
    assert _hour(20) in result["problem"]
    assert result["remaining_cash"] == D("7.3965994") and result["outstanding_debit"] == D("0.5012005")
    assert [e["kind"] for e in result["events"]] == ["start", "mark", "sale", "mark"]
    last = result["events"][-1]
    assert last["base"] == D("7.8977999") and last["equity"] == D("7.9952")


def _valid_lower_close(walk):
    args = _fixture("touch")
    args[1]["kucoin", "BTC", _hour(8)]["close"] = "0.47"
    result = walk(*args)
    assert result["unresolved"] == result["missing"] == result["invalid"] == 0
    assert result["marks"] == 2 and result["events"][2]["equity"] == D("7.96765997")


def tests(walk):
    complete = (("instant", 0, 8), ("gap", 1, 8), ("touch", 2, 10), ("time", 72, 79))
    missing = (
        ("touch", 7, "missing close"), ("touch", 8, "null close"),
        ("touch", 8, "wrong source"), ("touch", 9, "missing bar"),
        ("gap", 8, "missing exit open"), ("touch", 9, "missing stop low"),
        ("time", 79, "missing exit open"), ("time", 79, "wrong source"),
        ("time", 20, "earliest fault"),
    )
    invalid = (
        ("touch", 7, "broken close"), ("touch", 8, "nonfinite close"),
        ("time", 79, "zero opening"), ("touch", 8, "close below actual low"),
        ("touch", 8, "first touch earlier"), ("touch", 9, "untriggered stop"),
        ("touch", 7, "illegal mark notional"), ("touch", 7, "wrong entry price"),
        ("gap", 8, "wrong sale gross"), ("time", 79, "wrong sale gross"),
    )
    checks = [(_complete, (*params, omit)) for params in complete for omit in (False, True)]
    checks += [(_broken, (*params, label)) for label, cases in
               (("missing", missing), ("invalid", invalid)) for params in cases]
    checks.append((_prior_sale, ()))
    checks.append((_valid_lower_close, ()))
    failures = []
    for fn, params in checks:
        try:
            fn(walk, *params)
        except Exception as exc:
            failures.append((fn.__name__, params, type(exc).__name__, str(exc)))
    if failures:
        raise AssertionError(failures)
    return len(checks)


# Preserved first failed assertion at SHA-256
# 0dc9c8d49f5d8ae01056e53cfef18a33c696dbb9ea124eb3c54dfbc52638288c
# against walker 545404ab318b7d673cd24668af1315861db29a676e7ff9de2c954669e34ee252.
# The old mutation set close=0.47 at hour 8, above its low of 0.425426.
# The walker correctly withheld no value, so "type of hold" failed. Keep the
# original mutation callable and assert its actual valid result separately.
def first_failed_fixture(walk):
    _broken(walk, "touch", 8, "low above close", "invalid")
