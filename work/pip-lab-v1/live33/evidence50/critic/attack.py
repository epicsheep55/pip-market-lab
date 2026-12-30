"""PIP-460 public-matrix challenge. Synthetic fixtures and exact thresholds only."""
from copy import deepcopy
from pathlib import Path
from runpy import run_path


HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
STATES = {"complete", "missed", "open", "duplicate", "withheld"}


def examples():
    base = run_path(str(ROOT / "fiction.py"))["inputs"]()
    traps = {name: (head, a, b) for name, head, a, b, _ in
             run_path(str(HERE / "traps.py"))["facts"]()}

    def edited(**changes):
        copy = deepcopy(base)
        for path, value in changes.items():
            *parts, key = path.split("__")
            target = copy
            for part in parts:
                target = target[int(part) if part.isdigit() else part]
            target[key] = value
        return copy

    # Each row carries only a constraint on a public output, not a second matrix.
    yield "complete", base, {4}, {"complete"}
    for field, values in (("providers", ("unknown", "stale", "outage")),
                          ("source", ("summary", "probe")),
                          ("retained", (False,)), ("reviewed", (False,)),
                          ("market_review", (False,))):
        for value in values:
            yield f"{field}={value}", edited(**{field: value}), {1}, None
    yield "no_demand", edited(demand="none", response="not_requested"), {1}, None
    yield "unknown_demand", edited(demand="unknown", response="unknown"), {1,2}, None
    for status in ("unknown", "timeout", "stale", "one_way", "rejected", "skipped", "not_requested"):
        for historical in (False, True):
            yield f"{status}/{historical}", edited(response=status, earlier_pair=historical), {1,2}, None
    yield "veto", edited(receipt__market__rows__1__veto=True), {1}, None
    yield "market age 91", edited(receipt__market__rows__1__migration=909), {1}, None
    yield "foreign scan", edited(receipt__pair__scan_i=0), {1,2}, None
    yield "pair missing review", edited(pair_review=False), {1,2}, None
    yield "costs missing review", edited(cost_review=False), {1,2,3}, None
    yield "wrong cost receipt", edited(receipt__costs__sale__units_in=992), {1,2,3}, None
    yield "net off one", edited(receipt__costs__net_recovery=485175), {1,2,3}, None
    yield "debit off one", edited(receipt__costs__debit=501599), {1,2,3}, None
    for label, side, field, value in (
        ("wrong pool", "sale", "pool", 3), ("wrong asset", "sale", "asset", 3),
        ("wrong target", "buy", "units_in", 500001), ("wrong size", "buy", "units_in", 750000),
        ("short lot", "sale", "units_in", 992), ("long lot", "sale", "units_in", 994),
        ("age 61", "buy", "request", 939), ("request gap 13", "sale", "request", 953),
        ("expiry equality", "sale", "expiry", traps["expiry"][2]["sale_expiry"]),
        ("unsupported sale", "sale", "route", False), ("75 bps", "buy", "bps", 75)):
        changes = {f"receipt__{name}__{side}__{field}": value for name in ("pair", "costs")}
        yield label, edited(**changes), {1,2}, None
    n = traps["integer_lot"][0]["buy_minimum"]
    big = edited()
    for part in ("pair", "costs"):
        big["receipt"][part]["buy"]["minimum"] = n
        big["receipt"][part]["sale"]["units_in"] = traps["integer_lot"][2]["sale_units"]
    yield "rounded lot mismatch", big, {1,2}, None
    for field, value in (
        ("entry_confirmed", False), ("source_unseen", False), ("independent", False),
        ("eligible_rule", False), ("already_counted", True), ("profile", "watch74"),
        ("exit_case", "unrelated"), ("rule_at_exit", "other"), ("exit_at", 1201),
        ("exit_confirmed", False), ("reviewed_at", 98400), ("costs_verified", False),
        ("exit_units", 992), ("exit_units", 994), ("credit", None)):
        yield f"paper {field}={value}", edited(**{"paper__"+field: value}), {4}, STATES-{"complete"}
    yield "rounded exit mismatch", edited(paper__entry_units=n, paper__exit_units=n+1), {4}, STATES-{"complete"}
    for field, value in (("official", 4), ("verified_trades", 1), ("ready", True),
                         ("live_authority", True), ("mode", "real"), ("retained", 1),
                         ("reviewed", "yes"), ("providers", []), ("receipt", {}),
                         ("source", "assertion"), ("response", {})):
        yield "invalid "+field, edited(**{field:value}), {1}, None
    yield "invalid root", None, {1}, None


def check(result, stages, closes):
    if type(result) is not dict:
        return "missing result"
    for key, expected in (("official", 1), ("verified_trades", 0), ("live_authority", False),
                          ("ready", False)):
        if type(result.get(key)) is not type(expected) or result[key] != expected:
            return "invalid "+key
    if type(result.get("stage")) is not int or result["stage"] not in stages:
        return "unexpected stage"
    if type(result.get("quote_state")) is not str or not result["quote_state"].strip():
        return "missing quote state"
    if type(result.get("close_state")) is not str or result["close_state"] not in STATES:
        return "invalid close state"
    if result["stage"] != 4 and result["close_state"] == "complete":
        return "close before hypothetical prerequisites"
    if closes and result["close_state"] not in closes:
        return "unexpected close state"
    return None


def proof():
    assess = run_path(str(ROOT / "matrix.py"))["assess"]
    results, failures = {}, []
    for name, case, stages, closes in examples():
        original = deepcopy(case)
        try:
            answer = assess(case)
            problem = check(answer, stages, closes)
            if case != original:
                problem = "input mutated"
            if problem:
                failures.append(dict(case=name, problem=problem, result=answer))
            else:
                results[name] = answer["quote_state"]
        except Exception as exc:
            failures.append(dict(case=name, problem=type(exc).__name__, error=str(exc)[:140]))
    tested = len(results)+len(failures)
    for label, other in (("no_demand", "timeout/False"), ("no_demand", "skipped/False"),
                         ("no_demand", "unknown_demand"), ("rejected/True", "complete"),
                         ("rejected/True", "timeout/True")):
        if label in results and other in results:
            tested += 1
            if results[label] == results[other]:
                failures.append(dict(case=label+" vs "+other, problem="same quote caption",
                                     quote_state=results[label]))
    return dict(checks=tested, failures=len(failures), first=failures[0] if failures else None,
                affected=[x["case"] for x in failures], synthetic=True)
