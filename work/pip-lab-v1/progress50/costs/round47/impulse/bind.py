"""PIP-390. Bind earlier daily and changed cases without selecting a new leader."""
import csv
from collections import Counter
from decimal import Decimal as D, localcontext
from hashlib import sha256
from io import StringIO
from itertools import product
import json
from pathlib import Path


PINS = {
    "Cases.csv": "e5a1409ec55cb0ea301b7fb9acdc6b8d74a46f7fa3300ee0cabf51002af162f0",
    "Results.json": "be1479d778766dfa39c439d5c443811d3af8f95704d6f3a78636d2a8d18ac78b",
    "Frozen.json": "a3e3b416867b55b13e3ad8e3dbe2898aa17d0619dced8a1997401487cc175387",
}
RULES = ("daily", "25", "27", "29", "31", "35", "37", "41", "43")
WINDOWS = ("full", "restart")
FEEDS = ("binance", "kucoin")
FEES = ("0", "200")
KEYS = frozenset(product(RULES, WINDOWS, FEEDS, FEES))
MONEY = ("gross", "net", "cash", "buy_commission", "sell_commission",
         "buy_fixed", "sell_fixed", "buy_drag", "sell_drag", "drag", "fees")


def _need(ok, why):
    if not ok:
        raise ValueError(why)


def _pin(blob, expected):
    _need(sha256(blob).hexdigest() == expected, "Original source digest changed")
    return blob


def _count(text):
    _need(type(text) is str and text.isascii() and text.isdigit(), "Invalid recorded count")
    return int(text)


def _amounts(row, prefix):
    n, stops = (_count(row[prefix + k]) for k in ("sales", "stops"))
    _need(stops <= n, "Stops exceed sales")
    for side in ("buy", "sell"):
        _need(row[prefix + side + "_marks_missing"] == "0", "Missing price mark")
    _need(all(row[prefix + field] for field in MONEY), "Missing monetary field")
    values = {field: D(row[prefix + field]) for field in MONEY}
    _need(all(v.is_finite() for v in values.values()), "Nonfinite recorded value")
    fixed = D(row["micro"]) * n / 1_000_000
    _need(values["buy_fixed"] == values["sell_fixed"] == fixed, "Count and fixed charges disagree")
    _need(values["fees"] == values["buy_commission"] + values["sell_commission"] + 2*fixed,
          "Unreconciled fees")
    _need(values["drag"] == values["buy_drag"] + values["sell_drag"], "Unreconciled drag")
    _need(values["net"] == values["gross"] - values["fees"] - values["drag"]
          and values["cash"] == D(8) + values["net"], "Unreconciled net or cash")
    if n == 0:
        _need(all(v == 0 for k,v in values.items() if k != "cash"), "Nonempty zero-sale case")
    return n, stops, values


def _validate(rows):
    seen = set()
    with localcontext(prec=100):
        for row in rows:
            _need(None not in row and all(type(v) is str for v in row.values()), "Bad CSV shape")
            key = tuple(row.get(k) for k in ("rule", "window", "feed", "micro"))
            _need(key in KEYS and key not in seen, "Unexpected or duplicate case")
            seen.add(key)
            _need(row["missing"] == row["unresolved"] == "0", "Incomplete original ledger")
            leader = row["net_leader"]
            gain = D(row["net_leader_gain"])
            _need(gain.is_finite() and gain >= 0 and bool(leader) == (gain > 0), "Invalid net leader")
            n, stops, whole = _amounts(row, "")
            kept, retained_stops, reduced = _amounts(row, "net_drop_")
            _need(0 <= stops-retained_stops <= n-kept, "Impossible retained stop count")
            if leader:
                _need(leader in {"BNB", "BTC", "ETH", "SOL", "TAO", "XRP", "ZEC"}
                      and kept < n and whole["net"] - reduced["net"] == gain,
                      "Net omission mismatch")
            else:
                _need(kept == n and whole == reduced, "No positive coin means no omission")
    _need(seen == KEYS, "Incomplete 72-case archive")


def _link(result, frozen):
    _need(result["frozen"] == PINS["Frozen.json"] and result["per_case_sha256"] == PINS["Cases.csv"],
          "Unexpected prior links")
    _need("Plan.md" in frozen["method"] and "source/Sales.csv" in frozen["archived"],
          "Missing prior method or source pin")
    _need(result["historical"] is True and result["live_authority"] is False
          and result["verified_trades"] == 0 and result["new_simulations"] == 0
          and result["independent"] == len(KEYS), "Prior scope mismatch")


def _summary(rows, report):
    labels = Counter(r["net_leader"] or "(none)" for r in rows)
    published = report["net_drop"]["positive_leaders"]
    _need(len(rows) == report["cases"] and sum(int(r["sales"]) for r in rows) == report["sales"]
          and sum(int(r["stops"]) for r in rows) == report["stops"]
          and type(published) is dict and dict(labels) == published,
          "Prior count summary mismatch")


def load(p: Path) -> list[dict[str, str]]:
    base = p / "costs" / "round45"
    raw = {k: _pin((base/k).read_bytes(), h) for k, h in PINS.items()}
    result = json.loads(raw["Results.json"])
    _link(result, json.loads(raw["Frozen.json"]))
    table = csv.DictReader(StringIO(raw["Cases.csv"].decode("utf-8"), newline=""), strict=True)
    _need(table.fieldnames and len(set(table.fieldnames)) == len(table.fieldnames), "CSV header")
    rows = list(table)
    _validate(rows)
    _summary(rows, result["overall"])
    for rule, window in product(RULES, WINDOWS):
        _summary([r for r in rows if (r["rule"], r["window"]) == (rule, window)],
                 result["by_rule"][rule][window])
    for window, feed, fee in product(WINDOWS, FEEDS, FEES):
        _summary([r for r in rows if (r["window"], r["feed"], r["micro"]) == (window, feed, fee)],
                 result["by_fee_feed"]["/".join((window, feed, fee))])
    return rows


def tests():
    """Entirely invented fixture. No archive reads or case scoring."""
    def amounts(n, gross, fee):
        fixed = D(fee) * n / 1_000_000
        charge = D(".001") * n
        fees = 2 * (fixed + charge)
        net = gross - fees - 2 * charge
        fields = dict(sales=n, stops=0, gross=gross, net=net, cash=8+net,
                      buy_commission=charge, sell_commission=charge, fees=fees,
                      buy_fixed=fixed, sell_fixed=fixed, buy_drag=charge, sell_drag=charge,
                      drag=2*charge, buy_marks_missing=0, sell_marks_missing=0)
        return {k:str(v) for k,v in fields.items()}

    def fixture(key, kept):
        rule, window, feed, fee = key
        all_values = amounts(2, D(".10") if kept != 2 else D("-.01"), fee)
        subset = all_values if kept == 2 else amounts(kept, D(0), fee)
        gain = D(all_values["net"]) - D(subset["net"])
        return dict(rule=rule, window=window, feed=feed, micro=fee, missing="0", unresolved="0",
                    net_leader="ETH" if gain else "", net_leader_gain=str(gain), **all_values,
                    **{"net_drop_"+k: v for k,v in subset.items()})

    keys = sorted(KEYS)
    rows = [fixture(k, 1) for k in keys]
    _validate(rows)
    _validate([fixture(keys[0], 2)] + rows[1:])
    _validate([fixture(keys[0], 0)] + rows[1:])
    mixed = [fixture(keys[0], 2)] + rows[1:]
    summary = dict(cases=72, sales=144, stops=0,
                   net_drop=dict(positive_leaders={"ETH":71, "(none)":1}))
    _summary(mixed, summary)
    result = dict(frozen=PINS["Frozen.json"], per_case_sha256=PINS["Cases.csv"],
                  historical=True, live_authority=False, verified_trades=0, new_simulations=0,
                  independent=72)
    frozen = dict(method={"Plan.md":"synthetic"}, archived={"source/Sales.csv":"synthetic"})
    _link(result, frozen)
    failures = [
        (_validate, (rows[1:],)),
        (_validate, ([rows[1]] + rows[1:],)),
        (_summary, (mixed, summary | {"sales":143})),
        (_summary, (mixed, summary | {"net_drop":{"positive_leaders":{"BTC":71, "(none)":1}}})),
        (_pin, (b"modified", sha256(b"original").hexdigest())),
        (_link, (result | {"frozen":"changed"}, frozen)),
        (_link, (result | {"per_case_sha256":"changed"}, frozen)),
    ]
    for patch in (dict(feed="other"), dict(net_leader=""), dict(net_leader_gain="0"),
                  dict(net_leader_gain=".01"), dict(net_drop_sales="3"), dict(net_drop_sales="2"),
                  dict(net_drop_stops="1"), dict(unresolved="1"), dict(net_drop_buy_marks_missing="1"),
                  dict(net_drop_gross=""), dict(net_drop_buy_fixed=".01"), dict(drag=".02"),
                  dict(fees=".022"), dict(net_drop_cash="8"), dict(net_leader="", net_leader_gain="0")):
        failures.append((_validate, ([rows[0] | patch] + rows[1:],)))
    for i, (fn, args) in enumerate(failures):
        try:
            fn(*args)
        except ValueError:
            continue
        raise AssertionError(f"Accepted malformed fixture {i}")
    return 5 + len(failures)
