"""Exact cash and issuer presentation for an already independently audited PIP-608 outcome.

No disk, environment, clock, network, or account access. This is not a quote validator.
Percentages and USD amounts are integer pairs [numerator, denominator] or None.
"""
from fractions import Fraction as F


FIXED = ("AAPL", "AMZN", "GOOGL", "NVDA")
CODES = ("0", "5", "20")


def _need(test, message):
    if not test:
        raise ValueError(message)


def _issuer(symbol):
    return "GOOG" if symbol == "GOOGL" else symbol


def _pair(value):
    return None if value is None else list(value.as_integer_ratio())


def _case(row, code):
    state = row["status"]
    if state == "no_entry":
        _need(row["size"] == 0 and row["account"] == "40000" and row["net"] is None, "no entry")
        return dict(position_pct=None, account_pct=[0, 1], net_usd=None, ending_cash=[40000, 1],
                    idle_cash=[40000, 1], beats_cash=None)
    _need(state in ("priced", "missing bid", "insufficient bid"), "state")
    units = row["size"]
    _need(type(units) is int and units > 0, "opening quantity")
    cost = F(int(code), 10000)
    fixed = int(code != "0")
    amount = F(row["ask"]) * units
    debit = amount*(1+cost)+fixed
    idle = 40000-debit
    case = row["cases"][code]
    _need(amount > 0 and amount*F("1.002")+1 <= 4000, "stress cap")
    _need(F(case["debit"]) == debit and F(case["idle"]) == idle, "entry cash")
    if state != "priced":
        _need(all(case[k] is None for k in ("net", "recovery", "portfolio", "return_pct", "ratio")),
              "unpriced sale")
        return dict(position_pct=None, account_pct=None, net_usd=None, ending_cash=None,
                    idle_cash=_pair(idle), beats_cash=None)
    _need(type(row["bid_units"]) is int and row["bid_units"] >= units and F(row["bid"]) > 0, "exit")
    recovered = units*F(row["bid"])*(1-cost)-fixed
    ending = idle + recovered
    net = ending - 40000
    position = 100*net/debit
    _need([F(case[k]) for k in ("recovery", "portfolio", "net")] == [recovered, ending, net],
          "cash reconciliation")
    _need(case["ratio"] == _pair(position), "return denominator")
    return dict(position_pct=_pair(position), account_pct=_pair(net/400), net_usd=_pair(net),
                ending_cash=_pair(ending), idle_cash=_pair(idle), beats_cash=net > 0)


def project(outcome):
    """Project validated evidence only. Never substitutes a different ticker or imputes a sale."""
    _need(outcome["per_account"] == "40000" and outcome["allowed_budget"] == "4000", "account")
    _need(tuple(outcome["fixed"]) == FIXED, "fixed panel")
    a, b = outcome["tagged"], outcome["control"]
    assigned = a is not None or b is not None
    if assigned:
        _need(bool(a and b) and _issuer(a) != _issuer(b), "distinct issuer pair")
    data = outcome["results"]
    _need(set(data) == set(FIXED).union((a, b) if assigned else ()), "assignments")
    results = {t: dict(issuer=_issuer(t), status=r["status"],
                       cases={c: _case(r, c) for c in CODES}) for t, r in data.items()}
    pair = None
    if assigned and all(results[t]["status"] == "priced" for t in (a, b)):
        pair = {}
        for code in CODES:
            lhs, rhs = (F(*results[t]["cases"][code]["position_pct"]) for t in (a, b))
            pair[code] = _pair(lhs-rhs)
            shown = F(outcome["tagged_minus_control_pp"][code])
            _need(abs(shown-(lhs-rhs)) <= F(1, 2*10**18), "tagged spread")
    else:
        _need(outcome["tagged_minus_control_pp"] is None, "incomplete pair")
    priced = {r["issuer"] for r in results.values() if r["status"] == "priced"}
    entered = {r["issuer"] for r in results.values() if r["status"] != "no_entry"}
    overlaps = set(map(_issuer, FIXED)).intersection(map(_issuer, (a, b))) if assigned else set()
    return dict(unique_companies=len(set(map(_issuer, data))), unique_priced_companies=len(priced),
                unique_entered_companies=len(entered), ticker_count=len(data), issuer_overlaps=sorted(overlaps),
                tagged_minus_control_pp=pair, results=results)
