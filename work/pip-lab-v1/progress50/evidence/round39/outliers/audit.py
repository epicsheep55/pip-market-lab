"""Reconcile the eight archived peer-filter summaries and their sealed review."""
import csv
import hashlib
import json
from datetime import date
from decimal import Decimal as D, localcontext
from itertools import product
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
PREFIX = "ideas/round29/"
SOURCES = {
    PREFIX+"Accounts.csv": "42effa372b3de7a5a32959b4e7c5c155897461485eb52af26fd07bfacdfbbd24",
    PREFIX+"Agreement.json": "705053a7a98842c46a4532e211da7062e65015ad9686dd2d83cb8294236ebb59",
    PREFIX+"Plan.md": "92dce3cc484c2dadc4308678e4507efdf8886ffa15b6cd36b5daec591cf833fa",
    PREFIX+"Release.json": "63e3afdafebb467b1db4d8470bcacf0bd840f6d14bf36842648d8f6256e34f48",
    PREFIX+"Review.md": "bc815fbb4068bc9fcb638ca0f315f35e99b57f330ad5ca92614c0c8aed98dbfe",
}
WINDOWS = {"full": date(2025,8,1), "restart": date(2026,8,1)}
DAYS = {w: (date(2026,12,1)-start).days for w,start in WINDOWS.items()}
CASES = set(product(WINDOWS, ("kucoin","binance"), ("0","200")))
KEY = ["window","feed","micro"]


def _check(ok, reason):
    if not ok:
        raise ValueError(reason)


def _read(name):
    raw = (ROOT / PREFIX / name).read_bytes()
    _check(hashlib.sha256(raw).hexdigest() == SOURCES[PREFIX+name], "Changed "+name)
    return raw.decode("utf-8")


def _metadata(agreement, release, plan, review):
    # Verify the two seals against each other. Only the five listed inputs are opened.
    refs = release["files"]
    for name in ("Agreement.json","Plan.md","Review.md","Accounts.csv"):
        _check(refs[name] == SOURCES[PREFIX+name], "Release mismatch "+name)
    _check(release["agreement"] == refs["Agreement.json"], "Agreement seal")
    _check(agreement["files"]["Accounts.csv"] == refs["Accounts.csv"], "Account seal")
    for name in ("Accounts.csv","Reviews.csv","Sales.csv"):
        _check(agreement["files"][name] == refs[name]
               and agreement["critic"][name] == refs["critic/"+name]
               and agreement["critic"][name] != refs[name], "Independent record seal")
    for key, name in (("primary","retest/Receipt.json"),("freeze","Freeze.json"),
                      ("critic_freeze","critic/Arithmetic.json"),("program","check.py"),
                      ("schedule","critic/Schedule.csv"),("schedule","breadth/Choices.csv")):
        _check(agreement[key] == refs[name], "Comparison metadata "+key)
    _check("August 1, 2025 to November 30, 2026 inclusive UTC (487 days)" in plan
           and "overlapping August 1, 2026 restart through the same end (122 days)" in plan
           and "August 1, 2025 through November 30, 2026 UTC" in review
           and "Restart begins August 1, 2026 with the same end" in review
           and release["original_days"] == DAYS["full"] and release["restart_days"] == DAYS["restart"]
           and release["overlapping"] is True, "Calendar mismatch")
    _check(release["key"] == KEY and release["cases"] == len(CASES)
           and release["historical"] is True and agreement["verified"] == release["verified"]
           and agreement["passed"] is release["passed"] is False
           and agreement["accepted_for_live_use"] is release["accepted_for_live_use"] is False
           and agreement["new_quote_pairs"] == release["new_quote_pairs"] == 0, "Review status")


def _tests(r):
    cash = D(r["cash"])
    return dict(cash=cash > 8, passive=cash > D(r["passive"]), control=cash > D(r["control"]),
                no_best=D(r["no_best"]) > 8, no_asset=D(r["no_asset"]) > 8,
                sales=int(r["sales"]) >= 100, extra=r["micro"] == "200" and cash > 8)


def _score(rows, agreement):
    comparisons = agreement["comparisons"]
    _check(set(comparisons) == {"|".join(k) for k in CASES}, "Incomplete comparison grid")
    seen, totals = set(), {w:{} for w in WINDOWS}
    verified = dict(Accounts=0, Reviews=0, Sales=0)
    for r in rows:
        key = tuple(r[k] for k in KEY)
        _check(key in CASES and key not in seen, "Unexpected or duplicate account")
        seen.add(key)
        w = r["window"]
        v = comparisons["|".join(key)]
        _check(v["days"] == DAYS[w] and v["hours"] == 24*DAYS[w]
               and sum(v["counts"].values()) == 4*DAYS[w], "Review coverage")
        _check(r["missing"] == r["unresolved"] == "0" and not r["problem"]
               and D(r["outstanding_debit"]) == 0 and D(r["remaining_cash"]) == D(r["cash"])
               and v["counts"]["bought"] == int(r["sales"]), "Unresolved account or count")
        cash = D(r["cash"])
        by_coin = {k:D(x) for k,x in v["net_by_symbol"].items()}
        _check(cash == 8 + D(r["gross"]) - D(r["cost"]) == 8 + sum(by_coin.values())
               and cash-D(r["control"]) == D(v["delta"])
               and cash-max(D(0), *by_coin.values()) == D(r["no_asset"]), "Net mismatch")
        results = _tests(r)
        expected = dict(above_cash=results["cash"], above_daily=results["control"],
                        above_passive=results["passive"])
        if w == "full":
            expected.update({k:results[k] for k in ("no_asset","no_best","sales")})
        _check(v["tests"].keys() == expected.keys()
               and all(v["tests"][k] is flag for k,flag in expected.items()), "Decision mismatch")
        for metric, flag in results.items():
            totals[w][metric] = totals[w].get(metric,0) + int(flag)
        verified["Accounts"] += 1
        verified["Reviews"] += sum(v["counts"].values())
        verified["Sales"] += int(r["sales"])
    _check(seen == CASES and verified == agreement["verified"], "Missing case or review count")
    return totals


def proof():
    agreement = json.loads(_read("Agreement.json"))
    _metadata(agreement, json.loads(_read("Release.json")), _read("Plan.md"), _read("Review.md"))
    with localcontext() as context:
        context.prec = 50
        totals = _score(csv.DictReader(_read("Accounts.csv").splitlines()), agreement)
    return dict(round=29, **totals, review=(
        "The sealed comparison covers eight historical accounts. Every full case recorded "
        "97 sales. All 14 sales per restart repeated earlier records. Restart removals and "
        "the 100-sale count are additional diagnostics. No new quotes or trades were verified."))
