"""PIP-382. Match prior published cases without evaluating sales or changing a path."""
import csv
from decimal import Decimal as D, localcontext
from hashlib import sha256
from io import StringIO
from itertools import product
import json
from pathlib import Path


INDEX = "9a4ef0b4e93e197f31d48e90f6fd9f090d27238ed31a6a8afc474b982c3e4fa9"
RULES = ("daily", "25", "27", "29", "31", "35", "37", "41", "43")
KEYS = set(product(RULES, ("full", "restart"), ("kucoin", "binance"), (0, 200)))


def _require(ok, message):
    if not ok:
        raise ValueError(message)


def _index(pairs, expected):
    result = {}
    for key, record in pairs:
        _require(key in expected and key not in result, "Unknown or duplicate case")
        result[key] = record
    _require(set(result) == expected, "Incomplete case coverage")
    return result


def _archive(p):
    raw = (p / "ops/Ninth.json").read_bytes()
    _require(sha256(raw).hexdigest() == INDEX, "Changed prior release")
    pins = json.loads(raw)["inputs"]

    def read(name):
        raw = (p / name).read_bytes()
        _require(sha256(raw).hexdigest() == pins[name], "Changed " + name)
        return raw.decode("utf-8-sig")

    def table(name):
        return csv.DictReader(StringIO(read(name)), strict=True)

    def case(rule, row):
        return rule, row["window"], row["feed"], int(row["micro"])

    def accounts():
        # The daily evidence has already excluded crossed feeds and longer exits.
        for label, row in json.loads(read("evidence/round41/Cases.json")).items():
            window, feed, micro = label.split("|")
            yield ("daily", window, feed, int(micro)), row
        for rule in RULES[1:]:
            for row in table(f"ideas/round{rule}/Accounts.csv"):
                yield case(rule, row), row

    def independent():
        # The two releases use different labels. Account leader, never month leader.
        coins = json.loads(read("robustness/round43/Checks.json"))["concentration"]
        seen = set()
        for row in table("robustness/round43/Accounts.csv"):
            label = "|".join(row[k] for k in ("rule", "window", "feed", "micro"))
            coin = coins[label]
            seen.add(label)
            _require(int(row["missing"]) == int(row["partial"]) == 0
                     and D(row["net"]) == D(coin["net"])
                     and D(row["net_without_zec"]) == D(coin["other"]), "Incomplete monthly check")
            yield case(row["rule"].removeprefix("r"), row), dict(
                cash=row["cash"], sales=row["sales"], leader=coin["account_top"],
                removed=coin["account_top_net"], without_zec=D(coin["other"]) + 8)
        _require(seen == set(coins), "Unmatched concentration rows")
        for row in table("robustness/round44/Accounts.csv"):
            _require(D(row["cash"]) - D(row["top_net"]) == D(row["cash_without_top"]),
                     "Repeat-rule removal conflict")
            yield case("43", row), dict(cash=row["cash"], sales=row["sales"], leader=row["top"],
                                       removed=row["top_net"], without_zec=D(row["cash_without_zec"]))

    return _index(accounts(), KEYS), _index(independent(), KEYS)


def _match(row, account, independent):
    _require(int(account["missing"]) == int(account["unresolved"]) == 0,
             "Incomplete original account")
    _require(type(row["sales"]) is int and
             row["sales"] == int(account["sales"]) == int(independent["sales"]), "Sale count")
    for field in ("cash", "net_drop_cash", "net_drop_no_fees", "net_drop_gross_cash"):
        _require(type(row[field]) is D and row[field].is_finite(), "Missing exact balance")
    cash, dropped, leader = row["cash"], row["net_drop_cash"], row["net_leader"]
    _require(cash == D(account["cash"]) == D(independent["cash"]), "Published cash")
    _require(leader == account["top"] == independent["leader"], "Positive net leader")
    _require(cash >= dropped == D(account["no_asset"]) == cash - D(independent["removed"])
             and bool(leader) == (cash > dropped), "Published net omission")
    if leader == "ZEC":
        _require(dropped == independent["without_zec"], "ZEC omission")
    if not leader:
        # A no-removal case is the only direct link to full-account gross here.
        _require(row["net_drop_gross_cash"] == D(account["gross"]) + 8,
                 "Unchanged gross control")
    # An ordering constraint is not a prior independent price or fee result.
    _require(dropped <= row["net_drop_no_fees"] <= row["net_drop_gross_cash"],
             "Invalid refund order")


def check(p: Path, rows: list[dict]) -> dict:
    def entries():
        for r in rows:
            _require(type(r["micro"]) is int, "Fee must be an integer")
            yield (r["rule"], r["window"], r["feed"], r["micro"]), r

    submitted = _index(entries(), KEYS)
    with localcontext() as ctx:
        ctx.prec = 100
        accounts, independent = _archive(p)
        for key, row in submitted.items():
            _match(row, accounts[key], independent[key])
    return dict(exact_sales_cash_leader_and_net_omission=len(submitted),
                zec_omission_matches=sum(r["net_leader"] == "ZEC" for r in rows),
                gross_whole_account_controls=sum(not r["net_leader"] for r in rows),
                prior_exact_fee_refunds_after_leader_removal=0,
                prior_exact_gross_after_positive_leader_removal=0,
                excluded_refunds=["costs/round12", "costs/round16"],
                reason="Different end dates. The prior early Binance calendar also starts earlier.",
                independent_new_trials=0)


def tests():
    row = dict(sales=3, cash=D("8.5"), net_leader="ZEC", net_drop_cash=D("7.98"),
               net_drop_no_fees=D("8.01"), net_drop_gross_cash=D("8.03"))
    original = dict(sales="3", cash="8.50", top="ZEC", no_asset="7.98",
                    missing="0", unresolved="0", gross="0.61")
    peer = dict(sales="3", cash="8.5", leader="ZEC", removed="0.52", without_zec=D("7.98"))
    _match(row, original, peer)
    _match(dict(row, net_leader="ETH"), dict(original, top="ETH"),
           dict(peer, leader="ETH", without_zec=D("8.2")))
    # Use a loss-only account for the no-positive-leader example.
    unchanged = (dict(row, net_leader="", cash=D("7.5"), net_drop_cash=D("7.5"),
                      net_drop_no_fees=D("7.55"), net_drop_gross_cash=D("7.61")),
                 dict(original, top="", cash="7.5", no_asset="7.5", gross="-0.39"),
                 dict(peer, leader="", removed="0", cash="7.5"))
    _match(*unchanged)
    mismatch = (
        (dict(row, sales=2), original, peer),
        (dict(row, net_leader="BTC"), original, peer),
        (dict(row, net_drop_cash=D("7.979999")), original, peer),
        (dict(row, net_drop_no_fees=D("7.97")), original, peer),
        (dict(row, net_drop_no_fees=None), original, peer),
        (row, dict(original, unresolved="1"), peer),
        (row, original, dict(peer, without_zec=D("8.00"))),
        (row, original, dict(peer, removed="0.5")),
        (dict(unchanged[0], net_drop_gross_cash=D("7.62")), *unchanged[1:]),
    )
    for values in mismatch:
        try:
            _match(*values)
        except ValueError:
            continue
        raise AssertionError("Mismatched archive accepted")
    for cases in ([], [("a", 1), ("a", 2)], [("b", 1)]):
        try:
            _index(cases, {"a"})
        except ValueError:
            continue
        raise AssertionError("Missing, duplicated, or unknown label accepted")
    return 3 + len(mismatch) + 3
